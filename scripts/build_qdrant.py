"""
Bangun koleksi Qdrant `sop_docs` (embedding 256 dim + metadata ACL).

Jalankan:
  python -m onprem_ai ingest            # index hybrid (sekali / saat dokumen berubah)
  python -m onprem_ai ingest --qdrant    # isi vector store
  python -m onprem_ai ingest --qdrant --paksa   # bangun ulang dari nol

Mode:
  tanpa env        -> Qdrant lokal (storage/qdrant), tanpa Docker
  QDRANT_URL=...   -> Qdrant server (docker compose, port 6333)
"""

import sys

import _bootstrap  # noqa: F401

from onprem_ai.rag import acl  # noqa: E402
from onprem_ai.rag import store as vektor  # noqa: E402

if __name__ == "__main__":
    paksa = "--paksa" in sys.argv
    print(f"Target : {vektor.QDRANT_URL or vektor.DIR_QDRANT} (mode {vektor.mode()})")
    print(
        "Tier   : "
        + ", ".join(f"{src}={tier}" for src, tier in sorted(acl.tier_map().items()))
    )
    try:
        jumlah = vektor.bangun(paksa=paksa)
        print(f"=== QDRANT SIAP ===\nChunk: {jumlah}\nKoleksi: {vektor.KOLEKSI}")
    finally:
        vektor.tutup()
