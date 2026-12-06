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

import os
from pathlib import Path

import acl
import joblib
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    PointStruct,
    VectorParams,
)

BASE = Path(__file__).resolve().parent.parent
STORE = BASE / "storage" / "index.joblib"
DIR_QDRANT = BASE / "storage" / "qdrant"
KOLEKSI = "sop_docs"
QDRANT_URL = os.environ.get("QDRANT_URL", "").strip()
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "").strip() or None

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
            _klien = QdrantClient(path=str(DIR_QDRANT))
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
    if not STORE.exists():
        raise SystemExit("Index belum ada. Jalankan: python project-rag/rag/ingest.py")
    d = joblib.load(STORE)
    c = klien()
    payload = [_payload(ch) for ch in d["chunks"]]

    if _ada(c, KOLEKSI):
        if not paksa and c.count(KOLEKSI).count == len(payload):
            print(f"Koleksi '{KOLEKSI}' sudah berisi {len(payload)} chunk.")
            return c.count(KOLEKSI).count
        c.delete_collection(KOLEKSI)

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
    print(f"  public={tier.get(acl.PUBLIC, 0)}  restricted={tier.get(acl.RESTRICTED, 0)}")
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
        raise SystemExit(
            "Koleksi Qdrant belum ada. Jalankan: python project-rag/ingest_qdrant.py"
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


if __name__ == "__main__":
    bangun()
