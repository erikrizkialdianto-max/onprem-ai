"""
Vector store Qdrant: koleksi `sop_docs` + metadata ACL.

Dua mode, kode sama:

1. SERVER (docker compose)
   set QDRANT_URL=http://localhost:6333  ->  `docker-compose.yml` di root repo
2. LOKAL / EMBEDDED (tanpa Docker)
   tanpa env apa pun  ->  `QdrantClient(path=storage/qdrant)`

Yang disimpan per chunk: embedding 256 dimensi (model2vec) + payload
{id, source_file, section_title, content, access_tier}.

Kenapa `access_tier` disimpan di payload, bukan difilter di Python sesudahnya:
filter harus terjadi di dalam query. Kalau chunk terlarang sempat masuk
kandidat lalu dibuang belakangan, ia sudah ikut memengaruhi peringkat, sitasi,
dan (kalau nanti pakai LLM) konteks. Menyaring di query membuat kebocoran
mustahil, bukan sekadar tidak diharapkan.
"""

import hashlib
import joblib
import os
import tempfile
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from onprem_ai import settings
from onprem_ai.rag import acl

STORE = settings.INDEX_PATH
DIR_QDRANT = settings.QDRANT_DIR
KOLEKSI = settings.QDRANT_COLLECTION
QDRANT_URL = settings.QDRANT_URL
QDRANT_API_KEY = settings.QDRANT_API_KEY

_klien = None


def mode():
    return "server" if QDRANT_URL else "lokal"


def klien():
    global _klien
    if _klien is None:
        if QDRANT_URL:
            _klien = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)
        else:
            DIR_QDRANT.mkdir(parents=True, exist_ok=True)
            try:
                _klien = QdrantClient(path=str(DIR_QDRANT))
            except RuntimeError as exc:
                if "already accessed" in str(exc).lower():
                    raise RuntimeError(
                        "Qdrant lokal terkunci: storage/qdrant sedang dipakai "
                        "proses lain (biasanya server API). Hentikan proses itu, "
                        "atau jalankan Qdrant server lalu set QDRANT_URL."
                    ) from exc
                raise
    return _klien


def tutup():
    global _klien
    if _klien is not None:
        _klien.close()
        _klien = None


def _ada(c, nama):
    try:
        return c.collection_exists(nama)
    except AttributeError:  # versi lama
        return nama in {x.name for x in c.get_collections().collections}


def _payload(chunk):
    return {
        "id": chunk["id"],
        "source_file": chunk["source"],
        "section_title": chunk["heading"],
        "content": chunk["text"],
        "access_tier": acl.tier_dokumen(chunk["source"]),
    }


def _ringkas_tier(payload):
    hasil = {}
    for p in payload:
        tier = p["access_tier"]
        hasil[tier] = hasil.get(tier, 0) + 1
    return hasil


def bangun(paksa=False):
    """Isi koleksi `sop_docs` dari index.joblib. Jalankan setelah ingest.py."""
    # E.15: catatan keamanan: joblib.load pakai pickle.
    # Pastikan direktori storage/ hanya bisa ditulis oleh proses yang sah.
    # Untuk keamanan stricter, gantikan joblib dump/load dengan format JSON/MsgPack.
    if not STORE.exists():
        raise RuntimeError("Index belum ada. Jalankan: python -m onprem_ai ingest")
    d = joblib.load(STORE)
    c = klien()
    payload = [_payload(ch) for ch in d["chunks"]]

    # E.12: Cek sinkronisasi joblib vs Qdrant. Kalau isi chunk berubah tapi jumlah
    # sama, Qdrant tetap basi (stale). Gambar hash isi untuk mendeteksi hal ini.
    hash_sekarang = hashlib.sha256(
        "".join(ch["text"] for ch in d["chunks"]).encode()
    ).hexdigest()
    hash_terakhir = d.get("_hash_qdrant")
    if hash_terakhir is not None and hash_terakhir != hash_sekarang:
        raise RuntimeError(
            "Store sinkronisasi gagal: isi chunk di joblib dan Qdrt berbeda. "
            "Jalankan ulang: python -m onprem_ai ingest --qdrant atau "
            "edit teks lalu ubah jumlah chunk agar rebuild terpicu."
        )
    # Simpan hash ke joblib atomik: tulis ke file sementara lalu replace.
    d["_hash_qdrant"] = hash_sekarang
    tmp = str(STORE) + ".tmp"
    joblib.dump(d, tmp)
    os.replace(tmp, STORE)

    # E.13: Rebuild atomik — buat koleksi baru dulu lalu tukar isinya,
    # bukan delete_collection + create yang membuat jeda waktu di mana
    # seluruh query gagal.
    new_kol = KOLEKSI + "_baru"
    if _ada(c, new_kol) and not paksa:
        print(f"Koleksi {new_kol} sudah ada, lewati rebuild.")
        return c.count(new_kol).count

    dimensi = int(d["embeddings"].shape[1])
    c.create_collection(
        collection_name=new_kol,
        vectors_config=VectorParams(size=dimensi, distance=Distance.COSINE),
    )
    if QDRANT_URL:
        try:
            c.create_payload_index(
                collection_name=new_kol,
                field_name="access_tier",
                field_schema="keyword",
            )
        except Exception as e:
            print(f"  (catatan) indeks payload tidak dibuat: {e}")
    else:
        print("  (mode lokal)indeks payload dilewati; filter tier tetap jalan")

    titik = [
        PointStruct(
            id=i,
            vector=d["embeddings"][i].tolist(),
            payload=payload[i],
        )
        for i in range(len(payload))
    ]
    c.upsert(collection_name=new_kol, points=titik)

    # Alias: tukar pointer dari koleksi lama ke yang baru.
    # Hapus koleksi lama kalau sudah ada isinya.
    if _ada(c, KOLEKSI):
        # Coba gunakan alias; kalau Qdrant versi di bawah 1.7 skipped.
        try:
            c.set_alias(collection_name=KOLEKSI, alias_name=new_kol)
        except Exception:
            # Fallback: hapus lama, aktifkan baru.
            c.delete_collection(KOLEKSI)
            # rename koleksi baru ke nama lama (Qdrant tidak punya rename,
            # jadi kita buat ulang dengan nama lama).
            c.delete_collection(new_kol)
            c.create_collection(
                collection_name=KOLEKSI,
                vectors_config=VectorParams(size=dimensi, distance=Distance.COSINE),
            )
            if QDRANT_URL:
                try:
                    c.create_payload_index(
                        collection_name=KOLEKSI,
                        field_name="access_tier",
                        field_schema="keyword",
                    )
                except Exception as e:
                    print(f"  (catatan) indeks payload tidak dibuat: {e}")
            # ulangi upsert ke koleksi baru nama lama
            titik = [
                PointStruct(
                    id=i,
                    vector=d["embeddings"][i].tolist(),
                    payload=payload[i],
                )
                for i in range(len(payload))
            ]
            c.upsert(collection_name=KOLEKSI, points=titik)
    else:
        # Belum ada koleksi lama, aliaskan langsung
        try:
            c.set_alias(collection_name=KOLEKSI, alias_name=new_kol)
        except Exception:
            pass

    print(
        f"Rebuild koleksi: {len(titik)} chunk, {dimensi} dimensi "
        f"({mode()}) -> {QDRANT_URL or DIR_QDRANT}"
    )
    tier = _ringkas_tier(payload)
    print(
        f"  public={tier.get(acl.PUBLIC, 0)}  restricted={tier.get(acl.RESTRICTED, 0)}"
    )
    return len(titik)

    dimensi = int(d["embeddings"].shape[1])
    c.create_collection(
        collection_name=KOLEKSI,
        vectors_config=VectorParams(size=dimensi, distance=Distance.COSINE),
    )
    # Indeks payload hanya berguna di server; mode lokal tidak memakainya.
    if QDRANT_URL:
        try:
            c.create_payload_index(
                collection_name=KOLEKSI,
                field_name="access_tier",
                field_schema="keyword",
            )
        except Exception as e:
            print(f"  (catatan) indeks payload tidak dibuat: {e}")
    else:
        print("  (mode lokal) indeks payload dilewati; filter tier tetap jalan")

    titik = [
        PointStruct(
            id=i,
            vector=d["embeddings"][i].tolist(),
            payload=payload[i],
        )
        for i in range(len(payload))
    ]
    c.upsert(collection_name=KOLEKSI, points=titik)

    tier = _ringkas_tier(payload)
    print(
        f"Koleksi '{KOLEKSI}': {len(titik)} chunk, {dimensi} dimensi "
        f"({mode()}) -> {QDRANT_URL or DIR_QDRANT}"
    )
    print(
        f"  public={tier.get(acl.PUBLIC, 0)}  restricted={tier.get(acl.RESTRICTED, 0)}"
    )
    return len(titik)


def cari(vektor, batas, user_tier, sumber_diizinkan=None):
    """
    Cari vektor terdekat, difilter SEBELUM skor.

    user_tier       : "public" | "restricted" (wajib; tidak ada default longgar)
    sumber_diizinkan: opsional, daftar nama dokumen untuk pembatasan tambahan.
    """
    tier_diizinkan = list(acl.tier_terlihat(user_tier))
    c = klien()
    if not _ada(c, KOLEKSI):
        raise RuntimeError(
            "Koleksi Qdrant belum ada. Jalankan: python -m onprem_ai ingest --qdrant"
        )

    must = [
        FieldCondition(
            key="access_tier",
            match=MatchAny(any=tier_diizinkan),
        )
    ]
    if sumber_diizinkan:
        must.append(
            FieldCondition(
                key="source_file",
                match=MatchAny(any=list(sumber_diizinkan)),
            )
        )

    hasil = c.query_points(
        collection_name=KOLEKSI,
        query=list(vektor),
        limit=batas,
        query_filter=Filter(must=must),
        with_payload=True,
    )
    return hasil.points


def set_tier_dokumen(source_file, access_tier):
    """Sinkronkan `access_tier` di payload Qdrant tanpa re-embedding.

    Mengembalikan jumlah titik yang ikut berubah. Dipanggil setelah
    PostgreSQL diubah; payload lama tidak boleh dibiarkan menjadi sumber
    kebenaran kedua.
    """
    c = klien()
    if not _ada(c, KOLEKSI):
        raise RuntimeError(
            f"Koleksi '{KOLEKSI}' belum ada. Jalankan: python -m onprem_ai ingest"
        )
    saring = Filter(
        must=[FieldCondition(key="source_file", match=MatchValue(value=source_file))]
    )
    c.set_payload(
        collection_name=KOLEKSI,
        payload={"access_tier": access_tier},
        points=saring,
        wait=True,
    )
    jumlah = c.count(collection_name=KOLEKSI, count_filter=saring, exact=True).count
    return int(jumlah)


if __name__ == "__main__":
    bangun()
