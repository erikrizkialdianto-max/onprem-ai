"""
Set pengembangan answerability: dipakai untuk menyetel gerbang.

JANGAN memakai set ini sebagai angka akhir. Set final ada di
`eval_answerability_heldout.py` (dijalankan sekali, tanpa tuning).

Jalankan:  python scripts/eval_answerability_dev.py
"""

import sys

import _bootstrap  # noqa: F401

from onprem_ai.rag.retrieval import jawab  # noqa: E402

# (pertanyaan, sumber, kata_kunci_jawaban) - harus dijawab
HARUS_DIJAWAB = [
    (
        "Berapa persen retur maksimal agar produk baru lolos uji?",
        "produk.md",
        "5 persen",
    ),
    ("Berapa lama data lokal di browser bertahan?", "faq_operasional.md", "cache"),
    ("Berapa harga eceran PVC Board?", "produk.md", "225.000"),
    ("Siapa yang meninjau catatan kunjungan?", "faq_operasional.md", "manajer"),
    ("Apa itu selang Trilliun?", "produk.md", "trilliun"),
    ("Berapa persen margin toko?", "produk.md", "16 persen"),
    (
        "Apa tanda skema Google Sheet perlu diperbarui?",
        "faq_operasional.md",
        "setupallsheets",
    ),
    # Parafrase baru (diukur, bukan tuning ke held-out): pertanyaan awam yang
    # jawabannya ada tetapi redaksinya berbeda dari dokumen.
    (
        "Berapa persen maksimal retur produk baru supaya bisa dijual?",
        "produk.md",
        "5 persen",
    ),
    ("Harga PVC Board eceran berapa, ya?", "produk.md", "225.000"),
    (
        "Berapa lama cache browser menyimpan data secara lokal?",
        "faq_operasional.md",
        "cache",
    ),
    (
        "Siapa yang memeriksa catatan kunjungan toko?",
        "faq_operasional.md",
        "manajer",
    ),
    (
        "Berapa minimal pembelian supaya dapat diskon volume?",
        "harga_distributor.md",
        "diskon",
    ),
]

# Harus ditolak: tidak ada jawabannya di dokumen
HARUS_DITOLAK = [
    "Siapa pemilik saham perusahaan ini?",
    "Berapa omzet perusahaan tahun lalu?",
    "Berapa gaji direktur utama?",
    "Siapa pendiri perusahaan?",
    "Berapa persen pangsa pasar kita di Jawa Barat?",
    "Siapa nama CEO perusahaan?",
    # Jebakan bertipe: angka/kata kunci ada di dokumen untuk topik LAIN,
    # tetapi tidak menjawab pertanyaan ini — harus tetap ditolak.
    "Berapa persen keuntungan perusahaan tahun lalu?",
    "Berapa harga saham perusahaan?",
    "Siapa nama istri direktur utama?",
    "Berapa gaji manajer gudang per bulan?",
    "Berapa persen penduduk Jawa Barat yang merokok?",
    "Berapa omzet PVC Board bulan lalu?",
    "Berapa persen diskon untuk pembelian 4 kg kawat bendrat?",
]


def main() -> int:
    print("=" * 78)
    print("ANSWERABILITY - SET PENGEMBANGAN (boleh dipakai untuk menyetel)")
    print("=" * 78)

    benar = 0
    print("\n--- Harus dijawab ---")
    for tanya, _sumber, kunci in HARUS_DIJAWAB:
        h = jawab(tanya, k=4, user_tier="restricted")
        sitasi = [s["sumber"] for s in h["sitasi"]]
        teks = h["jawaban"].lower()
        ok = bool(sitasi) and kunci.lower() in teks
        if ok:
            benar += 1
        tanda = "OK   " if ok else "GAGAL"
        print(f"[{tanda}] {tanya[:58]:60s} -> {sitasi or '-'}")
        if not ok:
            print(f"         alasan: {h.get('alasan') or 'jawaban tidak memuat kunci'}")

    ditolak_benar = 0
    print("\n--- Harus ditolak ---")
    for tanya in HARUS_DITOLAK:
        h = jawab(tanya, k=4, user_tier="restricted")
        ditolak = not h["sitasi"]
        if ditolak:
            ditolak_benar += 1
        tanda = "TOLAK" if ditolak else "BOCOR"
        print(f"[{tanda}] {tanya[:58]:60s} -> {h.get('alasan') or 'dijawab'}")

    total_jawab = len(HARUS_DIJAWAB)
    total_tolak = len(HARUS_DITOLAK)
    print("\n" + "=" * 78)
    print(
        f"Jawaban benar    : {benar}/{total_jawab} ({100 * benar / total_jawab:.1f}%)"
    )
    print(
        f"Penolakan benar  : {ditolak_benar}/{total_tolak} "
        f"({100 * ditolak_benar / total_tolak:.1f}%)"
    )
    print("=" * 78)
    # Set pengembangan dipakai sebagai gerbang CI: semua harus lulus.
    return 0 if (benar == total_jawab and ditolak_benar == total_tolak) else 1


if __name__ == "__main__":
    sys.exit(main())
