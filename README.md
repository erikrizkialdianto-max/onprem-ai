# Belajar AI dari 0 — Computer Vision & NLP

Folder ini adalah ruang latihanmu. Setiap pelajaran punya file yang bisa langsung dijalankan.

## Cara menjalankan

```powershell
cd C:\Users\EliteBook\belajar-ai
python lesson01\01_nlp_dari_nol.py
python lesson01\02_cv_dari_nol.py
```

---

## Peta belajar (12 minggu, ±1 jam/hari)

### Fase 0 — Fondasi (Minggu 1)
Tujuan: paham bahwa **AI = matematika + data**, bukan sihir.

- Data itu angka: teks -> token -> angka; gambar -> pixel -> matriks
- numpy: array, shape, operasi matriks
- Fungsi: input -> proses -> output

Latihan: `lesson01/`

### Fase 1 — Dasar Machine Learning (Minggu 2–4)
- Supervised learning: fitur (X) dan label (y)
- Train / validation / test split
- Loss, gradient descent, overfitting
- Metrik: accuracy, precision, recall, F1, confusion matrix
- Model klasik: Naive Bayes, Logistic Regression, Decision Tree

Proyek: klasifikasi teks/angka sederhana.

### Fase 2 — NLP (Minggu 5–7)
- Tokenisasi, stopword, stemming (Bahasa Indonesia)
- Bag of Words -> TF-IDF
- Klasifikasi teks: sentimen, spam, kategori keluhan
- Embeddings & semantic search
- RAG (Retrieval-Augmented Generation): dokumen -> potongan -> cari -> jawab
- Evaluasi NLP: F1, RAGAS, deteksi halusinasi

Proyek: classifier keluhan pelanggan + pencarian semantik.

### Fase 3 — Computer Vision (Minggu 8–10)
- Gambar = matriks (H x W x C)
- Konvolusi & filter (edge, blur)
- CNN: kenapa lebih baik dari fully-connected untuk gambar
- Transfer learning (pakai model pra-latih)
- Deteksi objek (YOLO), segmentasi
- OCR / document AI

Proyek: klasifikasi gambar atau deteksi objek sederhana.

### Fase 4 — Multimodal & Deploy (Minggu 11–12)
- Vision-Language Model (gambar + teks)
- Menyambung model ke aplikasi web (API)
- Optimasi: latency, biaya, ukuran model
- Etika & keterbatasan model

Proyek akhir: satu aplikasi kecil end-to-end (web + model).

---

## Prinsip belajar yang saya pegang

1. **Konsep dulu, library kemudian.** Kalau paham cara kerja, ganti library jadi mudah.
2. **Satu pelajaran = satu file yang jalan.** Tidak ada teori tanpa praktik.
3. **Error itu bagian dari belajar.** Baca pesan error, jangan takut.
4. **Ukur, jangan menebak.** Setiap model diuji dengan metrik.

---

## Catatan lingkungan

- Python 3.14.7
- Sudah terpasang: numpy, pandas, Pillow
- Belum: scikit-learn, matplotlib, opencv, torch
- Kita tambah saat dibutuhkan, satu per satu.
