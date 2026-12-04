"""
Prediksi label untuk catatan baru.

Contoh:
  python project-nlp/predict.py "owner minta diskon tambahan"
  python project-nlp/predict.py            (mode interaktif)
"""

import sys
from pathlib import Path

import joblib

MODEL = Path(__file__).parent / "models" / "model_nlp.joblib"
model = joblib.load(MODEL)


def prediksi(teks):
    label = model.predict([teks])[0]
    prob = model.predict_proba([teks])[0]
    urut = prob.argsort()[::-1]
    kelas = model.named_steps["klasifikasi"].classes_
    print(f"Teks   : {teks}")
    print(f"Label  : {label}")
    print("Peluang:")
    for i in urut:
        print(f"  {kelas[i]:12s} {prob[i]*100:5.1f}%")
    print()


if len(sys.argv) > 1:
    prediksi(" ".join(sys.argv[1:]))
else:
    print("Ketik catatan kunjungan (kosongkan untuk keluar):")
    while True:
        try:
            t = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not t:
            break
        prediksi(t)
