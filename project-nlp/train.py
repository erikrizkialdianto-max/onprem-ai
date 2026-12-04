"""
Latih model NLP: klasifikasi catatan kunjungan BD.

Alur:
  teks -> TF-IDF (kata + potongan karakter) -> Logistic Regression -> label

Jalankan:  python project-nlp/train.py
"""

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

BASE = Path(__file__).parent
DATA = BASE / "data" / "catatan_kunjungan.csv"
MODEL = BASE / "models" / "model_nlp.joblib"
MODEL.parent.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# 1. Muat data
# ---------------------------------------------------------------------------
df = pd.read_csv(DATA)
print("=== DATASET ===")
print(f"Jumlah baris : {len(df)}")
print("Distribusi label:")
print(df["label"].value_counts().to_string())
print()

X = df["teks"].astype(str).values
y = df["label"].values

# ---------------------------------------------------------------------------
# 2. Bangun pipeline
#    - TF-IDF kata (1-2 kata): menangkap frasa seperti "minta diskon"
#    - TF-IDF karakter (3-5 huruf): tahan salah ketik & variasi kata
# ---------------------------------------------------------------------------
tfidf_kata = TfidfVectorizer(
    ngram_range=(1, 2),
    min_df=1,
    sublinear_tf=True,
)
tfidf_char = TfidfVectorizer(
    analyzer="char_wb",
    ngram_range=(3, 5),
    min_df=1,
    sublinear_tf=True,
)

model = Pipeline([
    ("fitur", FeatureUnion([
        ("kata", tfidf_kata),
        ("karakter", tfidf_char),
    ])),
    ("klasifikasi", LogisticRegression(
        C=2.0,
        max_iter=2000,
        class_weight="balanced",
        random_state=42,
    )),
])

# ---------------------------------------------------------------------------
# 3. Split: model dilatih pada data latih, diuji pada data yang BELUM PERNAH dilihat
# ---------------------------------------------------------------------------
X_latih, X_uji, y_latih, y_uji = train_test_split(
    X, y, test_size=0.25, random_state=42, stratify=y
)
model.fit(X_latih, y_latih)
pred = model.predict(X_uji)

print("=== HASIL UJI (data uji 25% yang tidak dipakai saat latihan) ===")
print(f"Jumlah latih: {len(X_latih)} | Jumlah uji: {len(X_uji)}")
akurasi = (pred == y_uji).mean()
print(f"Akurasi     : {akurasi*100:.1f}%")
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

# ---------------------------------------------------------------------------
# 4. Interpretasi: kata/frasa paling berpengaruh per kelas
# ---------------------------------------------------------------------------
model.fit(X, y)  # latih ulang dengan SEMUA data untuk model final
fitur = model.named_steps["fitur"]
nama_fitur = np.array(
    fitur.get_feature_names_out() if hasattr(fitur, "get_feature_names_out") else []
)
if len(nama_fitur) == 0:
    kata = list(tfidf_kata.get_feature_names_out())
    karakter = list(tfidf_char.get_feature_names_out())
    nama_fitur = np.array(
        [f"kata__{k}" for k in kata] + [f"karakter__{k}" for k in karakter]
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
    frasa = [nama_fitur[j] for j in teratas]
    print(f"{k:12s}: {', '.join(frasa)}")
print()

# ---------------------------------------------------------------------------
# 5. Simpan model
# ---------------------------------------------------------------------------
joblib.dump(model, MODEL)
print(f"Model disimpan ke: {MODEL}")
print()

# ---------------------------------------------------------------------------
# 6. Coba prediksi kalimat baru
# ---------------------------------------------------------------------------
contoh = [
    "Owner minta pricelist dikirim minggu depan",
    "Sudah closing order 2 palet hari ini",
    "Harga terlalu mahal minta turun",
    "Toko masih kontrak dengan supplier lama",
    "Pemilik tidak minat dan menolak ditemui",
]
print("=== CONTOH PREDIKSI ===")
for t in contoh:
    p = model.predict([t])[0]
    prob = model.predict_proba([t])[0]
    keyakinan = max(prob) * 100
    print(f"{t[:55]:55s} -> {p:12s} ({keyakinan:.0f}%)")
