"""
Bangun koleksi Qdrant dari index.joblib.

Jalankan:
  python project-rag/rag/ingest.py          # sekali / setiap dokumen berubah
  python project-rag/ingest_qdrant.py       # isi vector store
  python project-rag/ingest_qdrant.py --paksa   # bangun ulang dari nol
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "rag"))

import vektor  # noqa: E402

if __name__ == "__main__":
    paksa = "--paksa" in sys.argv
    try:
        jumlah = vektor.bangun(paksa=paksa)
        print(f"=== QDRANT SIAP ===\nChunk: {jumlah}\nLokasi: {vektor.DIR_QDRANT}")
    finally:
        vektor.tutup()
