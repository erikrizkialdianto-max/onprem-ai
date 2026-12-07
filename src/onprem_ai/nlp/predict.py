"""
Prediksi label untuk catatan baru.

Contoh:
  python -m onprem_ai predict "owner minta diskon tambahan"
  python -m onprem_ai predict        (mode interaktif)
"""

import sys

from onprem_ai.nlp.model import klasifikasi


def tampilkan(teks):
    hasil = klasifikasi(teks)
    print(f"Teks   : {teks}")
    print(f"Label  : {hasil['label']}")
    print("Peluang:")
    for kelas, peluang in sorted(
        hasil["probabilities"].items(), key=lambda x: x[1], reverse=True
    ):
        print(f"  {kelas:12s} {peluang * 100:5.1f}%")
    print()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        tampilkan(" ".join(argv))
        return 0

    print("Ketik catatan kunjungan (kosongkan untuk keluar):")
    while True:
        try:
            teks = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not teks:
            break
        tampilkan(teks)
    return 0
