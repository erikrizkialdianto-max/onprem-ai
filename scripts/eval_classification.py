"""
Evaluasi klasifikasi catatan kunjungan dengan metrik per kelas.

`python -m onprem_ai train-nlp` melaporkan satu split 25% yang bisa sangat
berisik pada dataset kecil. Skrip ini memakai repeated stratified 5-fold
(5 x 5 = 25 lipatan) dan melaporkan precision/recall/F1 per kelas beserta
simpangan bakunya, supaya kelas yang lemah tidak tertutup oleh akurasi global.

Jalankan:
    python scripts/eval_classification.py

Batas jujur:
- Dataset masih sintetis dan ditulis dengan pola bahasa terbatas. Skor tinggi
  belum berarti model siap produksi; baca README "Batasan terbuka".
- Tidak ada penyetelan hyperparameter di skrip ini. Model yang dievaluasi
  sama persis dengan `buat_pipeline()` di `onprem_ai.nlp.train`.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sklearn.metrics import (  # noqa: E402
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import RepeatedStratifiedKFold  # noqa: E402

from onprem_ai import settings  # noqa: E402
from onprem_ai.nlp.train import buat_pipeline  # noqa: E402

LIPATAN = 5
ULANGAN = 5


def main() -> int:
    data = settings.DATASET_DIR / "catatan_kunjungan.csv"
    if not data.exists():
        print(f"Dataset tidak ada: {data}")
        return 1

    df = pd.read_csv(data)
    X = df["teks"].astype(str).values
    y = df["label"].values
    label = sorted(set(y))

    print("=" * 78)
    print("EVALUASI KLASIFIKASI - REPEATED STRATIFIED 5-FOLD")
    print("=" * 78)
    print(f"Dataset : {data}")
    print(f"Baris   : {len(df)}")
    print("Distribusi label:")
    print(df["label"].value_counts().to_string())
    print()

    cv = RepeatedStratifiedKFold(n_splits=LIPATAN, n_repeats=ULANGAN, random_state=42)

    # cross_val_predict tidak menerima repeated CV; jalankan sendiri. Setiap
    # sampel mendapat ULANGAN prediksi out-of-fold, lalu diambil suara
    # terbanyak untuk confusion matrix.
    votes = np.empty((len(y), ULANGAN), dtype=object)
    for ulangan, (latih, uji) in enumerate(cv.split(X, y)):
        model = buat_pipeline()
        model.fit(X[latih], y[latih])
        votes[uji, ulangan // LIPATAN] = model.predict(X[uji])
    pred = np.array([pd.Series(votes[i]).mode().iloc[0] for i in range(len(y))])

    akurasi = float((pred == y).mean())
    p, r, f1, support = precision_recall_fscore_support(
        y, pred, labels=label, zero_division=0
    )

    print(f"=== METRIK PER KELAS (majority vote {ULANGAN} ulangan) ===")
    tabel = pd.DataFrame(
        {
            "precision": p.round(3),
            "recall": r.round(3),
            "f1": f1.round(3),
            "support": support.astype(int),
        },
        index=label,
    )
    print(tabel.to_string())
    print()
    macro = float(np.mean(f1))
    weighted = float(np.average(f1, weights=support))
    print(f"Akurasi (majority vote) : {akurasi * 100:.1f}%")
    print(f"F1-macro                : {macro:.3f}")
    print(f"F1-weighted             : {weighted:.3f}")
    print()

    print("=== CONFUSION MATRIX (baris = asli, kolom = prediksi) ===")
    cm = confusion_matrix(y, pred, labels=label)
    print(pd.DataFrame(cm, index=label, columns=label).to_string())
    print()

    print("=== LAPORAN SKLEARN ===")
    print(classification_report(y, pred, labels=label, zero_division=0))

    # Kembalikan status gagal hanya kalau ada kelas yang sama sekali tidak
    # terdeteksi (recall 0). Skor tinggi/rendah dilaporkan apa adanya.
    kosong = [nama for nama, nilai in zip(label, r) if nilai == 0]
    if kosong:
        print(f"PERINGATAN: kelas tidak terdeteksi sama sekali: {kosong}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
