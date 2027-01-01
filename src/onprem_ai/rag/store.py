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
import uuid

import joblib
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
    if _alias_target(c, nama) is not None:
        return True
    try:
        return c.collection_exists(nama)
    except AttributeError:  # versi lama
        return nama in {x.name for x in c.get_collections().collections}


def _hash_isi(chunks):
    """Sidik isi index. Dipakai untuk mendeteksi Qdrant yang basi."""
    return hashlib.sha256(
        "\n".join(f"{c['id']}\x1f{c['text']}" for c in chunks).encode("utf-8")
    ).hexdigest()


def _payload(chunk, hash_isi):
    return {
        "id": chunk["id"],
        "source_file": chunk["source"],
        "tenant_id": chunk.get("tenant_id") or acl.DEFAULT_TENANT,
        "section_title": chunk["heading"],
        "topik": chunk.get("topik") or "umum",
        "content": chunk["text"],
        "access_tier": acl.tier_dokumen(
            chunk["source"], chunk.get("tenant_id") or acl.DEFAULT_TENANT
        ),
        "index_hash": hash_isi,
    }


def _ringkas_tier(payload):
    hasil = {}
    for p in payload:
        tier = p["access_tier"]
        hasil[tier] = hasil.get(tier, 0) + 1
    return hasil


def _alias_target(c, nama):
    """Nama koleksi yang ditunjuk alias, atau None kalau bukan alias."""
    try:
        for a in c.get_aliases().aliases:
            if a.alias_name == nama:
                return a.collection_name
    except Exception:  # noqa: BLE001 - versi Qdrant lama tanpa dukungan alias
        return None
    return None


def _tukar_alias(c, koleksi_baru, alias):
    """Alihkan alias ke koleksi baru secara atomik (satu operasi Qdrant)."""
    from qdrant_client.models import (
        CreateAlias,
        CreateAliasOperation,
        DeleteAlias,
        DeleteAliasOperation,
    )

    lama = _alias_target(c, alias)
    operasi = []
    if lama:
        operasi.append(DeleteAliasOperation(delete_alias=DeleteAlias(alias_name=alias)))
    operasi.append(
        CreateAliasOperation(
            create_alias=CreateAlias(collection_name=koleksi_baru, alias_name=alias)
        )
    )
    c.update_collection_aliases(change_aliases_operations=operasi)
    return lama


def _payload_pertama(c, nama):
    titik, _ = c.scroll(collection_name=nama, limit=1, with_payload=True)
    return titik[0].payload if titik else {}


def bangun(paksa=False):
    """Isi koleksi dari index.joblib dan alihkan alias secara atomik.

    `paksa=False` melewati rebuild bila hash isi Qdrant sudah sama dengan
    index.joblib. `paksa=True` selalu membangun ulang.

    Catatan keamanan: joblib memakai pickle. Pastikan storage/ hanya bisa
    ditulis proses yang sah; format JSON/MsgPack lebih aman untuk produksi.
    """
    if not STORE.exists():
        raise RuntimeError("Index belum ada. Jalankan: python -m onprem_ai ingest")
    d = joblib.load(STORE)
    c = klien()
    hash_isi = _hash_isi(d["chunks"])

    target_lama = _alias_target(c, KOLEKSI)
    if not paksa and target_lama:
        hash_qdrant = _payload_pertama(c, target_lama).get("index_hash")
        if hash_qdrant == hash_isi:
            print(
                f"Koleksi '{KOLEKSI}' sudah sinkron (hash {hash_isi[:12]}); dilewati."
            )
            return c.count(KOLEKSI).count

    payload = [_payload(ch, hash_isi) for ch in d["chunks"]]

    # Nama unik per rebuild supaya alias bisa ditukar tanpa menimpa koleksi
    # yang sedang melayani query.
    baru = f"{KOLEKSI}_{uuid.uuid4().hex[:8]}"
    dimensi = int(d["embeddings"].shape[1])
    c.create_collection(
        collection_name=baru,
        vectors_config=VectorParams(size=dimensi, distance=Distance.COSINE),
    )
    if QDRANT_URL:
        try:
            c.create_payload_index(
                collection_name=baru,
                field_name="access_tier",
                field_schema="keyword",
            )
            c.create_payload_index(
                collection_name=baru,
                field_name="tenant_id",
                field_schema="keyword",
            )
        except Exception as e:  # noqa: BLE001
            print(f"  (catatan) indeks payload tidak dibuat: {e}")
    else:
        print("  (mode lokal) indeks payload dilewati; filter tier tetap jalan")

    titik = [
        PointStruct(id=i, vector=d["embeddings"][i].tolist(), payload=payload[i])
        for i in range(len(payload))
    ]
    c.upsert(collection_name=baru, points=titik)

    if target_lama:
        # Jalur normal: alias sudah ada, tukar dalam satu operasi atomik.
        _tukar_alias(c, baru, KOLEKSI)
        c.delete_collection(target_lama)
    elif _ada(c, KOLEKSI):
        # Migrasi sekali jalan dari koleksi nyata ke alias. Ada jeda singkat
        # antara delete dan pembuatan alias; setelah ini semua rebuild
        # berikutnya memakai jalur atomik di atas.
        c.delete_collection(KOLEKSI)
        _tukar_alias(c, baru, KOLEKSI)
    else:
        _tukar_alias(c, baru, KOLEKSI)

    print(
        f"Rebuild koleksi: {len(titik)} chunk, {dimensi} dimensi "
        f"({mode()}) -> {QDRANT_URL or DIR_QDRANT}"
    )
    tier = _ringkas_tier(payload)
    print(
        f"  public={tier.get(acl.PUBLIC, 0)}  restricted={tier.get(acl.RESTRICTED, 0)}"
    )
    print(f"  alias '{KOLEKSI}' -> {baru} (hash {hash_isi[:12]})")
    return len(titik)


def ada(nama=None):
    """True bila koleksi/alias `nama` (default: KOLEKSI) tersedia."""
    return _ada(klien(), nama or KOLEKSI)


def cari(vektor, batas, user_tier, sumber_diizinkan=None, tenant_id=acl.DEFAULT_TENANT):
    """
    Cari vektor terdekat, difilter SEBELUM skor.

    user_tier       : "public" | "restricted" (wajib; tidak ada default longgar)
    sumber_diizinkan: opsional, daftar nama dokumen untuk pembatasan tambahan.
    tenant_id       : tenant pemilik sesi. Dokumen tenant lain tidak pernah
                      masuk kandidat, bukan dibuang setelah skor.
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
        ),
        FieldCondition(
            key="tenant_id",
            match=MatchValue(value=tenant_id),
        ),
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


def set_tier_dokumen(source_file, access_tier, tenant_id=acl.DEFAULT_TENANT):
    """Sinkronkan `access_tier` di payload Qdrant tanpa re-embedding.

    Filter memakai tenant + source_file; dokumen bernama sama di tenant lain
    tidak ikut berubah.
    """
    c = klien()
    if not _ada(c, KOLEKSI):
        raise RuntimeError(
            f"Koleksi '{KOLEKSI}' belum ada. Jalankan: python -m onprem_ai ingest"
        )
    saring = Filter(
        must=[
            FieldCondition(key="source_file", match=MatchValue(value=source_file)),
            FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)),
        ]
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
