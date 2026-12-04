"""Demo RAG: ajukan beberapa pertanyaan dan lihat jawaban + sitasinya."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "rag"))
from rag import jawab  # noqa: E402

PERTANYAAN = [
    "Apa saja kategori catatan kunjungan?",
    "Bagaimana cara melindungi token API?",
    "Berapa margin toko untuk cat pelapis anti bocor?",
    "Apa yang harus dilakukan pada Fase 0 keamanan?",
    "Kapan keputusan produk baru diambil?",
    "Berapa gaji CEO perusahaan?",
]

for p in PERTANYAAN:
    hasil = jawab(p)
    print("=" * 78)
    print("TANYA :", p)
    print("JAWAB :", hasil["jawaban"])
    print(f"SKOR  : {hasil['skor_teratas']}")
    print("SITASI:")
    for s in hasil["sitasi"]:
        print(f"  - {s['sumber']} ({s['chunk']}) skor={s['skor']}")
    print()
