"""
Set uji final: pertanyaan baru, ditulis setelah semua perbaikan selesai,
dan hanya dijalankan sekali untuk pelaporan.

Jalankan:  python scripts/eval_final.py
"""

import _bootstrap  # noqa: F401

from onprem_ai.rag.retrieval import jawab  # noqa: E402

SET_UJI = [
    (
        "Bagaimana cara menangani kredensial di kode?",
        "faq_operasional.md",
        "environment variable",
    ),
    (
        "Apa yang dilakukan saat kunjungan pertama ke toko?",
        "sop_kunjungan.md",
        "Perkenalkan",
    ),
    ("Berapa harga toko PVC Board 12 mm?", "produk.md", "225.000"),
    ("Apa saja larangan pada sistem AI lokal?", "kebijakan_keamanan.md", "Dilarang"),
    ("Bagaimana backup harus diuji?", "kebijakan_keamanan.md", "restore"),
    ("Berapa jumlah kunjungan efektif minimal per minggu?", "sop_kunjungan.md", "8"),
    ("Apa yang harus dicatat saat toko menolak?", "faq_operasional.md", "alasan"),
    ("Apakah produk baru boleh langsung dijual tanpa uji?", "produk.md", "90 hari"),
    ("Bagaimana data dikirim saat koneksi terputus?", "faq_operasional.md", "antrean"),
    ("Siapa yang menyetujui aksi tulis agent?", "kebijakan_keamanan.md", "manusia"),
]

benar = 0
print("=" * 78)
print("SET UJI FINAL (sekali jalan)")
print("=" * 78)

for tanya, _sumber_benar, kata_kunci in SET_UJI:
    hasil = jawab(tanya)
    sumber_dapat = hasil["sitasi"][0]["sumber"] if hasil["sitasi"] else "-"
    ada_kunci = kata_kunci.lower() in hasil["jawaban"].lower()
    benar += 1 if ada_kunci else 0
    tanda = "OK  " if ada_kunci else "GAGAL"
    print(f"[{tanda}] {tanya[:50]:50s} -> {sumber_dapat}")
    if not ada_kunci:
        print(f"        jawaban: {hasil['jawaban'][:90]}")

print("=" * 78)
print(f"Akurasi jawaban: {benar / len(SET_UJI) * 100:.1f}%  ({benar}/{len(SET_UJI)})")
print("=" * 78)
