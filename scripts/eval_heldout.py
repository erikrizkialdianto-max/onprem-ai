"""
Held-out test: pertanyaan BARU yang tidak dipakai saat menyetel retrieval.

Tujuannya jujur: kalau angka di eval.py 100%, itu karena set uji ikut
dipakai untuk tuning. Set ini ditulis terpisah dan hanya dijalankan sekali,
supaya terlihat performa yang lebih realistis.

Jalankan:  python scripts/eval_heldout.py
"""

import _bootstrap  # noqa: F401

from onprem_ai.rag.retrieval import jawab  # noqa: E402

SET_UJI = [
    ("Apa fungsi VLAN pada server AI?", "kebijakan_keamanan.md", "VLAN"),
    ("Berapa lama uji lapangan produk baru?", "produk.md", "90 hari"),
    (
        "Siapa yang membuat invoice setelah closing?",
        "faq_operasional.md",
        "administrasi",
    ),
    ("Bagaimana cara memulihkan data utama?", "faq_operasional.md", "tarik data"),
    ("Apa itu kawat bendrat?", "produk.md", "kawat"),
    ("Berapa harga eceran yang disarankan untuk cat 4 kg?", "produk.md", "165.000"),
    (
        "Apa yang dilakukan jika skema Google Sheet masih lama?",
        "faq_operasional.md",
        "setupAllSheets",
    ),
    ("Kapan VPN wajib digunakan?", "kebijakan_keamanan.md", "VPN"),
    (
        "Berapa lama toko yang menolak ditinjau ulang?",
        "faq_operasional.md",
        "tiga bulan",
    ),
    ("Apa yang dilakukan agent pada fase awal?", "kebijakan_keamanan.md", "membaca"),
    ("Berapa ketebalan PVC Board yang tersedia?", "produk.md", "12 mm"),
    ("Apa itu MFA?", "kebijakan_keamanan.md", "multifaktor"),
]

benar = 0
print("=" * 78)
print("HELD-OUT TEST (tidak dipakai saat tuning)")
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
        print(f"        kata kunci '{kata_kunci}' tidak muncul")

print("=" * 78)
print(
    f"Akurasi jawaban held-out: {benar / len(SET_UJI) * 100:.1f}%  ({benar}/{len(SET_UJI)})"
)
print("=" * 78)
