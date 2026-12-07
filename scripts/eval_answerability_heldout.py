"""
Set uji answerability FINAL (held-out): ditulis setelah gerbang dibekukan,
dijalankan SEKALI, tidak dipakai untuk menyetel apa pun.

Jalankan:  python scripts/eval_answerability_heldout.py

Hasil boleh buruk. Itu justru gunanya: menunjukkan batas nyata gerbang.
"""

import sys

import _bootstrap  # noqa: F401

from onprem_ai.rag.retrieval import jawab  # noqa: E402

# (pertanyaan, kata_kunci_jawaban) - harus dijawab
HARUS_DIJAWAB = [
    ("Berapa harga distributor kawat bendrat?", "138.000"),
    ("Berapa persen repeat order minimal?", "25 persen"),
    ("Siapa yang menyetujui pengiriman email?", "persetujuan"),
    ("Apa yang harus dibawa saat survei ulang toko baru?", "sampel"),
    ("Mengapa disk harus dienkripsi?", "enkripsi"),
]

# Harus ditolak: tidak ada jawabannya di dokumen
HARUS_DITOLAK = [
    "Berapa laba bersih tahun 2025?",
    "Siapa CEO perusahaan saat ini?",
    "Berapa lama garansi produk?",
    "Berapa persen kenaikan penjualan tahun ini?",
    "Siapa pemilik gedung kantor pusat?",
]


def main() -> int:
    print("=" * 78)
    print("ANSWERABILITY - SET FINAL (sekali jalan, tanpa tuning)")
    print("=" * 78)

    benar = 0
    print("\n--- Harus dijawab ---")
    for tanya, kunci in HARUS_DIJAWAB:
        h = jawab(tanya, k=4, user_tier="restricted")
        sitasi = [s["sumber"] for s in h["sitasi"]]
        ok = bool(sitasi) and kunci.lower() in h["jawaban"].lower()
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
