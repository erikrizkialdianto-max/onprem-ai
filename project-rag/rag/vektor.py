"""
Vector store Qdrant, mode lokal (tanpa Docker, tanpa server).

Kenapa Qdrant dan bukan matriks numpy:
- numpy cocok untuk 25 chunk, tapi tidak punya filter metadata, tidak punya
  indeks ANN, dan seluruh matriks harus ada di memori.
- Qdrant menyimpan payload per chunk (sumber, judul) sehingga bisa memfilter
  dokumen yang boleh diakses SEBELUM skor dihitung. Itu syarat access control.

Yang disimpan: embedding 256 dimensi + payload {id, sumber, judul}.
Teks chunk tetap di index.joblib supaya tidak diduplikasi.

Mode lokal memakai file di storage/qdrant/ dan hanya boleh dibuka satu proses.
"""

from pathlib import Path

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
KOLEKSI = "dokumen"

_klien = None


def klien():
    global _klien
    if _klien is None:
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


def bangun(paksa=False):
    """Isi koleksi dari index.joblib. Jalankan setelah ingest.py."""
    if not STORE.exists():
        raise SystemExit("Index belum ada. Jalankan: python project-rag/rag/ingest.py")
    d = joblib.load(STORE)
    c = klien()

    if _ada(c, KOLEKSI):
        if not paksa and c.count(KOLEKSI).count == len(d["chunks"]):
            print(f"Koleksi '{KOLEKSI}' sudah berisi {len(d['chunks'])} chunk.")
            return c.count(KOLEKSI).count
        c.delete_collection(KOLEKSI)

    dimensi = int(d["embeddings"].shape[1])
    c.create_collection(
        collection_name=KOLEKSI,
        vectors_config=VectorParams(size=dimensi, distance=Distance.COSINE),
    )

    titik = [
        PointStruct(
            id=i,
            vector=d["embeddings"][i].tolist(),
            payload={
                "id": chunk["id"],
                "sumber": chunk["source"],
                "judul": chunk["heading"],
            },
        )
        for i, chunk in enumerate(d["chunks"])
    ]
    c.upsert(collection_name=KOLEKSI, points=titik)
    print(f"Koleksi '{KOLEKSI}': {len(titik)} chunk, {dimensi} dimensi -> {DIR_QDRANT}")
    return len(titik)


def cari(vektor, batas, sumber_diizinkan=None):
    """Cari vektor terdekat. sumber_diizinkan = daftar nama dokumen (filter)."""
    c = klien()
    if not _ada(c, KOLEKSI):
        raise SystemExit(
            "Koleksi Qdrant belum ada. Jalankan: python project-rag/ingest_qdrant.py"
        )

    saringan = None
    if sumber_diizinkan:
        saringan = Filter(must=[
            FieldCondition(
                key="sumber",
                match=MatchAny(any=list(sumber_diizinkan)),
            )
        ])

    hasil = c.query_points(
        collection_name=KOLEKSI,
        query=list(vektor),
        limit=batas,
        query_filter=saringan,
        with_payload=True,
    )
    return hasil.points


if __name__ == "__main__":
    bangun()
