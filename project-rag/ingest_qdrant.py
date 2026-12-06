"""
Bangun koleksi Qdrant `sop_docs` (embedding 256 dim + metadata ACL).

Jalankan:
  python project-rag/rag/ingest.py              # index hybrid (sekali / berubah)
  python project-rag/ingest_qdrant.py           # isi vector store
  python project-rag/ingest_qdrant.py --paksa   # bangun ulang dari nol

Mode:
  tanpa env        -> Qdrant lokal (storage/qdrant), tanpa Docker
  QDRANT_URL=...   -> Qdrant server (docker compose, port 6333)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "rag"))

import acl  # noqa: E402
import vektor  # noqa: E402

if __name__ == "__main__":
    paksa = "--paksa" in sys.argv
    print(f"Target : {vektor.QDRANT_URL or vektor.DIR_QDRANT} (mode {vektor.mode()})")
    print("Tier   : " + ", ".join(
        f"{src}={tier}" for src, tier in sorted(acl.TIER_DOKUMEN.items())
    ))
    try:
        jumlah = vektor.bangun(paksa=paksa)
        print(f"=== QDRANT SIAP ===\nChunk: {jumlah}\nKoleksi: {vektor.KOLEKSI}")
    finally:
        vektor.tutup()
