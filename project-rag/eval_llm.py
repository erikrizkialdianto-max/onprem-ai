"""
Bandingkan mode ekstraktif vs LLM pada set uji yang SAMA.

Catatan metodologi: set ini sudah pernah dipakai mengukur mode ekstraktif,
jadi ini perbandingan A/B (adil karena soal identik), bukan estimasi bebas
untuk mode LLM. Untuk estimasi bebas, perlu set baru yang belum pernah dilihat.

Jalankan:  python project-rag/eval_llm.py
"""

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "rag"))
from rag import jawab as jawab_ekstraktif  # noqa: E402
from generate import jawab_llm, MODEL  # noqa: E402

SET_UJI = [
    ("Kalau ada serangan prompt injection, itu diuji di fase berapa?", "kebijakan_keamanan.md", "Fase 6"),
    ("Apakah agent boleh mengirim email sendiri tanpa izin?", "kebijakan_keamanan.md", "persetujuan"),
    ("Produk apa yang dipakai untuk plafon dan tahan air?", "produk.md", "PVC"),
    ("Berapa persen retur maksimal agar produk baru lolos uji?", "produk.md", "5 persen"),
    ("Apa yang terjadi kalau produk baru tidak memenuhi target?", "produk.md", "dihentikan"),
    ("Bagaimana cara mengembalikan data kalau hilang?", "faq_operasional.md", "tarik data"),
    ("Apa tanda bahwa skema Google Sheet perlu diperbarui?", "faq_operasional.md", "setupAllSheets"),
    ("Apa yang harus dibawa saat survei ulang toko baru?", "sop_kunjungan.md", "sampel"),
    ("Apakah boleh menyimpan token di JavaScript browser?", "faq_operasional.md", "token"),
    ("Mengapa disk harus dienkripsi?", "kebijakan_keamanan.md", "enkripsi"),
    ("Berapa lama data lokal di browser bertahan?", "faq_operasional.md", "cache"),
    ("Apa itu selang Trilliun?", "produk.md", "selang"),
    ("Siapa pemilik saham perusahaan ini?", None, None),
    ("Berapa omzet perusahaan tahun lalu?", None, None),
]


def jalankan(nama, fungsi):
    benar = salah = 0
    tolak_benar = tolak_salah = 0
    detik = []
    gagal = []

    print("=" * 78)
    print(f"MODE: {nama}")
    print("=" * 78)

    for tanya, sumber_benar, kata_kunci in SET_UJI:
        hasil = fungsi(tanya)
        detik.append(hasil.get("detik", 0.0))

        if sumber_benar is None:
            if hasil["skor_teratas"] == 0.0:
                tolak_benar += 1
                tanda = "OK  "
            else:
                tolak_salah += 1
                tanda = "GAGAL"
            print(f"[{tanda}] {tanya[:50]:50s} -> ditolak={hasil['skor_teratas'] == 0.0}")
            continue

        kunci = kata_kunci.lower() in hasil["jawaban"].lower()
        sumber_ok = any(s["sumber"] == sumber_benar for s in hasil["sitasi"])
        if kunci and sumber_ok:
            benar += 1
            tanda = "OK  "
        else:
            salah += 1
            tanda = "GAGAL"
            gagal.append(tanya)
        print(f"[{tanda}] {tanya[:50]:50s} -> {hasil['sitasi'][0]['sumber'] if hasil['sitasi'] else '-'}")

    total = benar + salah
    print("-" * 78)
    print(f"Jawaban benar    : {benar}/{total} ({benar/total*100:.1f}%)")
    print(f"Penolakan benar  : {tolak_benar}/{tolak_benar+tolak_salah}")
    print(f"Rata-rata detik  : {statistics.mean(detik):.1f}")
    print(f"Median detik     : {statistics.median(detik):.1f}")
    if gagal:
        print("Gagal:")
        for g in gagal:
            print(f"  - {g}")
    print()
    return benar, total, tolak_benar, tolak_benar + tolak_salah


if __name__ == "__main__":
    e = jalankan("ekstraktif (tanpa LLM)", jawab_ekstraktif)
    l = jalankan(f"LLM lokal ({MODEL})", jawab_llm)

    print("=" * 78)
    print("PERBANDINGAN")
    print("=" * 78)
    print(f"Ekstraktif : {e[0]}/{e[1]} benar, {e[2]}/{e[3]} penolakan benar")
    print(f"LLM        : {l[0]}/{l[1]} benar, {l[2]}/{l[3]} penolakan benar")
