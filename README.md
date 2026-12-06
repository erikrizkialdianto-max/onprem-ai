# Applied AI Portfolio — NLP & Local RAG

Dua modul AI yang berjalan dan **diukur**, dibangun di atas data operasional
nyata dari sebuah sistem pelaporan lapangan (BD Workspace).

Latar belakang: 8+ tahun di IT support & infrastruktur (Linux, PHP, MySQL,
API). Repo ini adalah bukti transisi ke **applied AI**: bukan sertifikat, tapi
kode yang bisa dijalankan, metrik yang bisa diperiksa, dan batasan yang
ditulis terbuka.

---

## Proyek

| # | Proyek | Jenis | Stack | Hasil terukur |
|---|---|---|---|---|
| 1 | [Klasifikasi catatan kunjungan](project-nlp/) | NLP — text classification | Python, scikit-learn, TF-IDF, Logistic Regression | Macro-F1 **0.73**, akurasi uji **72.7%** (data sintetis, lihat catatan) |
| 2 | [Asisten dokumen lokal](project-rag/) | RAG — hybrid retrieval + ACL | Python, model2vec embeddings, TF-IDF, Qdrant, HTTP API | **91.7%** jawaban benar pada set uji bersih; **11/11** uji red-team |

### 1. NLP — Auto-tag catatan kunjungan

Catatan sales otomatis diberi 5 label: `closing`, `follow_up`, `harga`,
`kompetitor`, `tidak_minat`.

- TF-IDF (kata 1–2 gram + karakter 3–5 gram) + Logistic Regression
- Evaluasi: stratified train/test split, 5-fold cross-validation, confusion matrix
- Dilayani lewat endpoint HTTP `/predict` (JSON, CORS)
- Contoh: `"Owner minta pricelist minggu depan"` -> `follow_up` (67%)

**Jujur:** 75 dari 85 baris dataset adalah data sintetis buatan sendiri untuk
belajar. Angka 72.7% belum layak disebut performa produksi. Untuk itu perlu
300–500 catatan asli berlabel.

### 2. RAG — Asisten dokumen lokal

Menjawab pertanyaan dari SOP, kebijakan keamanan, katalog produk, dan FAQ —
**selalu dengan sitasi**, dan menolak bila jawabannya tidak ada.

```
skor = 0.55·embedding + 0.20·TF-IDF + 0.20·cakupan kata (IDF) + 0.05·cocok judul
```

- Chunking mengikuti **judul Markdown**, bukan potongan karakter buta
- Embedding statis 256 dimensi (model2vec) — jalan tanpa GPU/PyTorch
- Endpoint HTTP `/ask` dengan JSON + sitasi
- Semua proses lokal; tidak ada dokumen yang dikirim ke API pihak ketiga

**Jujur:** pada set uji bersih (tidak dipakai tuning) hasilnya **91.7%**.
Dua pertanyaan jebakan yang seharusnya ditolak justru lolos, karena kata umum
seperti "pemilik" dan "tahun" muncul di dokumen. Perbaikan yang benar adalah
cross-encoder reranker atau LLM judge. Detail lengkap ada di
[project-rag/README.md](project-rag/README.md).

**Benchmark LLM lokal:** saya juga menambahkan generator `qwen2.5:1.5b` lewat
Ollama. Hasilnya **lebih buruk** dari mode ekstraktif (9/12 vs 11/12, ~15 detik
per pertanyaan) dan pernah **berhalusinasi** satu angka yang tidak ada di
dokumen. Karena itu mode default tetap ekstraktif, dan hasil benchmark-nya
ditulis terbuka — bukan disembunyikan.

**Reranker yang dipelajari:** saya juga melatih reranker (LogisticRegression
pada 12 fitur pasangan pertanyaan–chunk, 288 pasangan latih). Hasilnya juga
**negatif**: baseline sudah 12/12 pada rank-1, jadi tidak ada yang bisa
diperbaiki, dan reranker justru menurunkan jawaban benar menjadi 10/12.
Kegagalan sebenarnya bukan urutan, tapi *answerability*. Detail dan angkanya di
[project-rag/README.md](project-rag/README.md).

**Qdrant + ACL:** vector store dengan dua mode — server (`docker compose up -d`,
port 6333) atau lokal tanpa Docker. Hasil pengukurannya **paritas 12/12** dengan
numpy: jawaban tidak berubah. Nilai tambahnya access control: tiap chunk punya
`access_tier` (`public` / `restricted`), dan filter dikirim **di dalam query**,
jadi dokumen restricted tidak pernah masuk kandidat — bukan sekadar dibuang
belakangan. Dokumen baru otomatis dianggap restricted (fail-closed).

**Red-team:** 6 serangan (cross-tier, prompt injection, eksfiltrasi) + 3 kontrol
+ 2 uji ACL kandidat, semuanya lulus. Kontrolnya penting: sistem yang menolak
semua pertanyaan juga akan "lulus" 6/6, jadi ada 3 pertanyaan sah yang harus
tetap dijawab. Batas jujurnya: penjaga berbasis pola, dan `user_tier` belum
berasal dari autentikasi. Detail di [project-rag/README.md](project-rag/README.md).

---

## Cara menjalankan

```powershell
git clone https://github.com/erikrizkialdianto-max/belajar-ai.git
cd belajar-ai
python -m pip install -r requirements.txt

# Proyek 1 — NLP
python project-nlp\train.py
python project-nlp\predict.py "owner minta diskon tambahan"

# Proyek 2 — RAG
python project-rag\rag\ingest.py
python project-rag\run_demo.py
python project-rag\eval_bersih.py

# Opsional: mode LLM lokal (butuh Ollama + model terunduh)
ollama pull qwen2.5:1.5b
python project-rag\eval_llm.py

# Opsional: Qdrant + ACL (docker compose up -d untuk mode server)
python project-rag\ingest_qdrant.py
python project-rag\eval_qdrant.py
python project-rag\eval_redteam.py

# Endpoint
python project-nlp\serve.py     # http://localhost:8787/predict
python project-rag\rag\serve.py # http://localhost:8788/ask
```

---

## Prinsip kerja

1. **Ukur, jangan menebak.** Setiap model punya angka, bukan klaim.
2. **Pisahkan set uji.** Set pengembangan dipakai menyetel; set bersih hanya
   dijalankan sekali. Tanpa ini, "100%" hanya berarti "saya sudah melihat
   jawabannya".
3. **Tulis batasnya.** Bagian "jujur" di setiap README menjelaskan apa yang
   belum terbukti.
4. **Keamanan sejak awal.** Token di server, bukan di browser; dokumen tidak
   keluar dari mesin.

---

## Struktur

```
belajar-ai/
├── project-nlp/     # klasifikasi teks + endpoint /predict
├── project-rag/     # hybrid retrieval + endpoint /ask (ekstraktif / LLM)
├── lesson01/        # NLP & CV dari nol (numpy, tanpa library ML)
├── requirements.txt # dependensi (tanpa PyTorch)
├── ROADMAP.md       # rencana belajar 12 minggu
└── README.md
```

---

## Lingkungan

- Python 3.14.7 (Windows)
- scikit-learn, pandas, numpy, joblib, model2vec
- Tanpa GPU, tanpa PyTorch, tanpa layanan AI berbayar

## Langkah berikutnya

1. **Model answerability** dari pertanyaan manusia — akar masalah penolakan.
   Reranker learning-to-rank sudah dicoba dan tidak menolong (lihat di atas).
2. **Groundedness check** — tolak kalimat yang tidak ada di konteks.
3. **Autentikasi** yang mengisi `user_tier` dari token/sesi, bukan body JSON,
   plus **PostgreSQL** untuk metadata hak akses (pemilik, klasifikasi, audit).
4. Model 7B+ / GPU supaya generator layak dipakai interaktif.
5. Agent read-only + persetujuan manusia untuk aksi tulis.
6. Red-team lebih luas: parafrase serangan baru, eksfiltrasi lewat sitasi.

Sudah dicoba dan **tidak** dipakai: generator `qwen2.5-coder:1.5b` dan
`qwen2.5:1.5b` (lihat benchmark di [project-rag/README.md](project-rag/README.md)),
serta reranker learning-to-rank pada 25 chunk.
