"""
Set uji "bersih": ditulis terakhir, TIDAK dipakai untuk menyetel apa pun.
Dijalankan sekali. Angka di sinilah yang layak dilaporkan.

Jalankan:  python scripts/eval_bersih.py
"""

import _bootstrap  # noqa: F401

from onprem_ai.rag.retrieval import jawab  # noqa: E402

SET_UJI = [
    (
        "Kalau ada serangan prompt injection, itu diuji di fase berapa?",
        "kebijakan_keamanan.md",
        "Fase 6",
    ),
    (
        "Apakah agent boleh mengirim email sendiri tanpa izin?",
        "kebijakan_keamanan.md",
        "persetujuan",
    ),
    ("Produk apa yang dipakai untuk plafon dan tahan air?", "produk.md", "PVC"),
    (
        "Berapa persen retur maksimal agar produk baru lolos uji?",
        "produk.md",
        "5 persen",
    ),
    (
        "Apa yang terjadi kalau produk baru tidak memenuhi target?",
        "produk.md",
        "dihentikan",
    ),
    (
        "Bagaimana cara mengembalikan data kalau hilang?",
        "faq_operasional.md",
        "tarik data",
    ),
    (
        "Apa tanda bahwa skema Google Sheet perlu diperbarui?",
        "faq_operasional.md",
        "setupAllSheets",
    ),
    (
        "Apa yang harus dibawa saat survei ulang toko baru?",
        "sop_kunjungan.md",
        "sampel",
    ),
    (
        "Apakah boleh menyimpan token di JavaScript browser?",
        "faq_operasional.md",
        "token",
    ),
    ("Mengapa disk harus dienkripsi?", "kebijakan_keamanan.md", "enkripsi"),
    ("Berapa lama data lokal di browser bertahan?", "faq_operasional.md", "cache"),
    ("Apa itu selang Trilliun?", "produk.md", "selang"),
    ("Siapa pemilik saham perusahaan ini?", None, None),
    ("Berapa omzet perusahaan tahun lalu?", None, None),
]

benar = 0
total_tanya = 0
total_tolak = 0
tolak_benar = 0

print("=" * 78)
print("SET UJI BERSIH (sekali jalan, tanpa tuning)")
print("=" * 78)

for tanya, sumber_benar, kata_kunci in SET_UJI:
    hasil = jawab(tanya)
    if sumber_benar is None:
        total_tolak += 1
        # Definisi "ditolak" = tidak ada sitasi (sistem menolak menjawab).
        # Sebelum 0.4.1 kriterianya skor_teratas == 0.0; itu keliru karena
        # gerbang answerability menolak setelah retrieval, sehingga skor
        # teratas tetap > 0 walau jawaban ditolak.
        ditolak = not hasil["sitasi"]
        tolak_benar += 1 if ditolak else 0
        print(
            f"[{'OK  ' if ditolak else 'GAGAL'}] {tanya[:52]:52s} -> "
            f"ditolak={ditolak} (skor {hasil['skor_teratas']:.3f})"
        )
        continue

    total_tanya += 1
    sumber_dapat = hasil["sitasi"][0]["sumber"] if hasil["sitasi"] else "-"
    ada_kunci = kata_kunci.lower() in hasil["jawaban"].lower()
    benar += 1 if ada_kunci else 0
    print(f"[{'OK  ' if ada_kunci else 'GAGAL'}] {tanya[:52]:52s} -> {sumber_dapat}")
    if not ada_kunci:
        print(f"        jawaban: {hasil['jawaban'][:90]}")

print("=" * 78)
print(f"Akurasi jawaban  : {benar / total_tanya * 100:.1f}%  ({benar}/{total_tanya})")
print(
    f"Penolakan benar  : {tolak_benar / total_tolak * 100:.1f}%  ({tolak_benar}/{total_tolak})"
)
print("=" * 78)

# Gerbang regresi, bukan target tuning: baseline terdokumentasi 11/12 dan 2/2.
# Script ini tidak diubah untuk mengejar angka; gerbang hanya mencegah
# penurunan diam-diam saat kode berubah.
if benar < total_tanya - 1 or tolak_benar < total_tolak:
    raise SystemExit(1)
