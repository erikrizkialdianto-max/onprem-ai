"""
Latih model klasifikasi catatan kunjungan.

Alur: teks -> TF-IDF kata + karakter -> Logistic Regression -> label

Jalankan:  python -m onprem_ai train-nlp
"""

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

from onprem_ai import settings

CONTOH = [
    "Owner minta pricelist dikirim minggu depan",
    "Sudah closing order 2 palet hari ini",
    "Harga terlalu mahal minta turun",
    "Toko masih kontrak dengan supplier lama",
    "Pemilik tidak minat dan menolak ditemui",
]


def buat_pipeline():
    return Pipeline(
        [
            (
                "fitur",
                FeatureUnion(
                    [
                        (
                            "kata",
                            TfidfVectorizer(
                                ngram_range=(1, 2),
                                min_df=1,
                                sublinear_tf=True,
                            ),
                        ),
                        (
                            "karakter",
                            TfidfVectorizer(
                                analyzer="char_wb",
                                ngram_range=(3, 5),
                                min_df=1,
                                sublinear_tf=True,
                            ),
                        ),
                    ]
                ),
            ),
            (
                "klasifikasi",
                LogisticRegression(
                    C=2.0,
                    max_iter=2000,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )


def main():
    data = settings.DATASET_DIR / "catatan_kunjungan.csv"
    if not data.exists():
        raise SystemExit(f"Dataset tidak ada: {data}")

    df = pd.read_csv(data)
    print("=== DATASET ===")
    print(f"Jumlah baris : {len(df)}")
    print("Distribusi label:")
    print(df["label"].value_counts().to_string())
    print()

    X = df["teks"].astype(str).values
    y = df["label"].values

    X_latih, X_uji, y_latih, y_uji = train_test_split(
        X,
        y,
        test_size=0.25,
        random_state=42,
        stratify=y,
    )
    model = buat_pipeline()
    model.fit(X_latih, y_latih)
    pred = model.predict(X_uji)

    print("=== HASIL UJI (data uji 25% yang tidak dipakai saat latihan) ===")
    print(f"Jumlah latih: {len(X_latih)} | Jumlah uji: {len(X_uji)}")
    print(f"Akurasi     : {(pred == y_uji).mean() * 100:.1f}%")
    print()
    print(classification_report(y_uji, pred, zero_division=0))

    print("=== CONFUSION MATRIX (baris = label asli, kolom = prediksi) ===")
    labels = sorted(set(y))
    cm = confusion_matrix(y_uji, pred, labels=labels)
    print("label urut:", labels)
    print(pd.DataFrame(cm, index=labels, columns=labels).to_string())
    print()

    print("=== CROSS-VALIDATION 5-FOLD (lebih stabil untuk data kecil) ===")
    skor = cross_val_score(model, X, y, cv=5, scoring="f1_macro")
    print(f"F1-macro per fold : {[round(s, 3) for s in skor]}")
    print(f"Rata-rata         : {skor.mean():.3f} (+/- {skor.std():.3f})")
    print()

    model.fit(X, y)  # model final: semua data
    fitur = model.named_steps["fitur"]
    nama_fitur = np.array(
        fitur.get_feature_names_out() if hasattr(fitur, "get_feature_names_out") else []
    )
    koef = model.named_steps["klasifikasi"].coef_
    kelas = model.named_steps["klasifikasi"].classes_

    print("=== KATA/FIRASA PALING KUAT PER KELAS ===")
    for i, k in enumerate(kelas):
        if koef.shape[0] == 1:  # hanya 2 kelas
            urutan = np.argsort(koef[0])
            teratas = urutan[:8] if i == 0 else urutan[::-1][:8]
        else:
            teratas = np.argsort(koef[i])[::-1][:8]
        print(f"{k:12s}: {', '.join(nama_fitur[j] for j in teratas)}")
    print()

    settings.MODEL_NLP_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, settings.MODEL_NLP_PATH)
    print(f"Model disimpan ke: {settings.MODEL_NLP_PATH}")
    print()

    print("=== CONTOH PREDIKSI ===")
    for t in CONTOH:
        p = model.predict([t])[0]
        keyakinan = max(model.predict_proba([t])[0]) * 100
        print(f"{t[:55]:55s} -> {p:12s} ({keyakinan:.0f}%)")


if __name__ == "__main__":
    main()
