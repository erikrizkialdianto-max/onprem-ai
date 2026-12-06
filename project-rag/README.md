# Project RAG — Asisten Dokumen Lokal (Hybrid Retrieval)

Modul kedua untuk mengubah BD Workspace dari dashboard menjadi sistem berbasis
AI. Modul ini menjawab pertanyaan dari **dokumen internal** (SOP, kebijakan,
katalog produk, FAQ) dan **selalu menyertakan sitasi** ke dokumen asal.

Sengaja dibuat **lokal**: tidak ada data yang dikirim ke API pihak ketiga.

---

## Kenapa hybrid (embedding + TF-IDF)

| Pendekatan | Kuat di | Lemah di |
|---|---|---|
| TF-IDF | istilah persis: `setupAllSheets`, `138.000`, `MFA` | parafrase: "dicatat" vs "catat" |
| Embedding (model2vec) | makna & parafrase | angka, nama fungsi, kode |
| **Hybrid (dipakai)** | keduanya | butuh dua index |

Skor akhir:

```
skor = 0.55 * cosine(embedding) + 0.20 * cosine(tfidf) + 0.20 * cakupan_kata + 0.05 * cocok_judul
```

`cakupan_kata` memakai bobot **IDF**, jadi kata khas seperti "larangan" atau
"kredensial" lebih menentukan daripada kata umum seperti "sistem" atau "lokal".

---

## Hasil pengukuran (jujur, bukan klaim)

| Set uji | Jumlah | Hasil | Catatan |
|---|---|---|---|
| Set pengembangan | 18 + 3 jebakan | 100% / 3 dari 3 ditolak | **Dipakai untuk menyetel**, jadi angka ini optimistis |
| Held-out pertama | 12 | 91,7% → 100% setelah perbaikan | Menemukan bug nyata: kata pendek (`MFA`, `API`) dibuang filter |
| Set bersih (final) | 12 + 2 jebakan | **91,7% jawaban benar** | Dijalankan sekali, tanpa tuning |
| Set final kedua | 10, tanpa jebakan | 10/10 | Dijalankan sekali di sesi ini. Tanpa jebakan, jadi tidak lebih kuat dari angka di atas |

### Yang gagal di set bersih (dan kenapa)

1. **"Bagaimana cara mengembalikan data kalau hilang?"** → ditolak, padahal
   jawabannya ada ("dapat dipulihkan dengan tombol tarik data"). Dua chunk
   bersaing dengan skor nyaris sama (0,290 vs 0,258).
2. **"Siapa pemilik saham perusahaan ini?"** dan **"Berapa omzet tahun lalu?"**
   → **tidak ditolak**, padahal jawabannya tidak ada di dokumen.

Penyebab nomor 2: kata umum seperti "pemilik", "tahun", "lalu" muncul di
dokumen, sehingga skor cakupan terlihat tinggi. Model kemiripan **tidak bisa
membedakan "topiknya ada" dari "jawabannya ada"**.

Ini batas nyata dari retrieval berbasis kemiripan, bukan bug yang bisa ditambal
dengan menaikkan ambang — menaikkan ambang akan ikut menolak pertanyaan sah.

**Sudah dicoba, belum berhasil:**

| Pendekatan | Hasil jebakan | Catatan |
|---|---|---|
| Ambang coverage (sekarang) | 0/2 | kata umum menaikkan cakupan |
| Hakim LLM (`mode: "llm"`) | 1/2 | menolak lebih sering, tapi ikut menolak soal sah |
| Reranker learning-to-rank | 0/2 | probabilitas tumpang tindih; lihat bagian reranker |

Kesimpulan: masalahnya bukan ambang dan bukan urutan, tapi **answerability** —
perlu model yang dilatih dari pertanyaan manusia untuk menilai "konteks ini
cukup atau tidak".

---

## Generator LLM lokal: hasil benchmark (dan mengapa saya TIDAK memakainya sebagai default)

Mode LLM menambah tiga hal: jawaban berupa kalimat sendiri, gerbang topik, dan
pengukuran latency. Hasilnya di mesin ini (i5-6300U, RAM 8 GB, tanpa GPU):

| Mode | Jawaban benar | Penolakan benar | Rata-rata | Median |
|---|---|---|---|---|
| Ekstraktif (default) | **11/12 (91,7%)** | 0/2 | < 0,1 detik | < 0,1 detik |
| LLM `qwen2.5:1.5b` | 9/12 (75,0%) | **1/2** | **15,3 detik** | **14,4 detik** |

**Kesimpulan jujur: untuk korpus sekecil ini, LLM 1,5B di CPU belum layak
mengalahkan kutipan langsung.** Mode LLM tetap disediakan lewat
`"mode": "llm"`, tapi default-nya ekstraktif.

Latency tidak stabil: pada mesin yang sama saya melihat **14–45 detik** per
pertanyaan tergantung beban CPU. Untuk pemakaian interaktif, itu sudah terlalu
lambat tanpa GPU.

### Empat kegagalan yang tercatat

1. **Halusinasi.** Untuk "Apa tanda skema Google Sheet perlu diperbarui?",
   model menjawab *"perlu diperbarui jika data lokal di browser bertahan lebih
   dari 24 jam"*. Angka 24 jam **tidak ada** di dokumen mana pun. Ini bukti
   bahwa instruksi "jangan menambah informasi luar" tidak cukup untuk model kecil.
2. **Salah ambil konteks.** "Bagaimana mengembalikan data kalau hilang?"
   dijawab dengan mekanisme antrean offline (bagian sinkronisasi), bukan
   pemulihan data. Akar masalahnya di retrieval, bukan di generator.
3. **Hakim topik tidak stabil.** Pertanyaan ya/tidak ("boleh menyimpan token di
   JavaScript?") sering dinilai "tidak ada informasi" karena model mencampur
   "jawabannya tidak" dengan "tidak ada jawaban". Dengan `temperature: 0` pun
   keputusan bisa berubah antar-jalan.
4. **Hasil tidak deterministik.** Soal "Apa yang terjadi kalau produk baru tidak
   memenuhi target?" **gagal** saat eval (jawaban tidak memuat kata "dihentikan")
   tapi **benar** ketika dijalankan ulang manual dengan soal yang sama. Artinya
   `temperature: 0` tidak menjamin output identik di CPU — satu angka eval
   tunggal bukan bukti yang bisa diulang persis. Ini alasan tambahan untuk tidak
   menjadikannya default.

### Model yang dicoba

| Model | Catatan |
|---|---|
| `qwen2.5-coder:1.5b` | sering menulis hanya `[1]` atau mengulang pertanyaan; tidak dipakai |
| `qwen2.5:1.5b` | jauh lebih baik, tapi masih berhalusinasi pada pertanyaan "tanda/gejala" |

### Yang benar-benar dibutuhkan untuk produksi

1. **Reranker** (cross-encoder) untuk memperbaiki retrieval sebelum generator.
2. **Groundedness check**: verifikasi setiap kalimat jawaban benar-benar ada di konteks.
3. **Model lebih besar** (7B+) atau server dengan GPU — 1,5B di CPU terlalu lemah.
4. **Set uji lebih besar** (100+ pertanyaan) supaya selisih 2 soal tidak dianggap signifikan.

---

## Reranker yang dipelajari: hasilnya NEGATIF (dan kenapa saya berhenti)

Bobot hybrid di `rag.py` (0.55/0.20/0.20/0.05) saya pilih manual. Pertanyaan
wajar: kalau bobotnya *dipelajari* dari data, apakah lebih baik?

**Setup.** Setiap chunk dibuatkan satu pertanyaan oleh LLM lokal (24 pertanyaan),
ditambah 12 pertanyaan jebakan. Kandidat diambil dari retrieval hybrid
(hard negative), label positif = chunk sumber. 288 pasangan, 12 fitur
(embedding, TF-IDF, coverage IDF, kecocokan judul, bigram, LCS, IDF kata yang
hilang, panjang chunk, skor hybrid, selisih skor, peringkat), LogisticRegression
dengan `GroupKFold` per pertanyaan.

| Ukuran | Baseline hybrid | Hybrid + reranker |
|---|---|---|
| Rank-1 sumber (set bersih) | **12/12** | **12/12** |
| Jawaban benar (set bersih) | **11/12 (91,7%)** | 10/12 (83,3%) |
| Jebakan ditolak | 0/2 | 0/2 |
| Cross-validation rank-1 | — | 23/24 (95,8%) |
| CV: recall dalam-domain / jebakan ditolak | — | 100% / 100% |

**Kenapa gagal.** Dua alasan yang bisa diukur:

1. **Tidak ada ruang perbaikan.** Baseline sudah menempatkan sumber yang benar
   di peringkat 1 untuk **12 dari 12** soal. Reranker tidak bisa memperbaiki
   urutan yang sudah benar — ia hanya bisa merusaknya, dan itu yang terjadi
   (satu soal jadi ditolak).
2. **Masalahnya bukan urutan, tapi "bisa dijawab atau tidak".** Probabilitas
   tertinggi tumpang tindih: dalam-domain **0,49–1,00**, jebakan **0,54** dan
   **0,81**. Tidak ada ambang yang memisahkan keduanya.

**Pelajaran metodologi.** CV terlihat bagus (rank-1 95,8%, jebakan ditolak
100%) tapi **tidak berpindah ke soal buatan manusia**. Pertanyaan latih dibuat
LLM dari teks chunk, jadi distribusinya terlalu mirip teks sumber. Angka CV
pada 24 pertanyaan sintetis bukan bukti.

**Status.** Kode tetap ada (`rag/rerank.py`, `train_reranker.py`,
`eval_rerank.py`) sebagai eksperimen yang bisa dijalankan ulang, **bukan**
default. Yang benar-benar dibutuhkan adalah penilai *answerability* pada
pasangan (pertanyaan, konteks) yang dilatih dari pertanyaan manusia — bukan
reranker pada korpus 25 chunk.

### Bug yang ditemukan saat mengerjakan ini

`ingest.py` memberi nomor chunk yang **reset di setiap judul**, sehingga
beberapa chunk berbagi `id` yang sama (mis. `faq_operasional.md#0`). Untuk
sitasi tidak fatal, tapi untuk label latih fatal: semua pertanyaan menunjuk
chunk pertama. Sudah diperbaiki (nomor unik per dokumen) dan index dibangun
ulang.

---

## Qdrant: vector store + filter dokumen (access control)

Pada 25 chunk, matriks numpy sudah cukup. Tapi numpy tidak punya **filter
metadata**: semua chunk selalu ikut diskor. Untuk sistem internal, itu masalah —
dokumen yang tidak boleh diakses user tetap bisa muncul sebagai jawaban.

Qdrant dipakai dalam **mode lokal** (`QdrantClient(path=...)`, tanpa Docker,
tanpa server). Yang disimpan hanya embedding 256 dimensi + payload
`{id, sumber, judul}`; teks chunk tetap di `index.joblib` supaya tidak dobel.

Alurnya dua tahap: Qdrant mengambil 20 kandidat terdekat **sesudah filter**,
lalu skor hybrid yang sama dihitung ulang di kandidat itu.

### Hasil pengukuran

| Ukuran | numpy | Qdrant |
|---|---|---|
| Top-1 sumber sama (12 soal) | — | **12/12** |
| Jawaban benar (set bersih) | 11/12 (91,7%) | **11/12 (91,7%)** |
| Filter dokumen | tidak ada | **lulus** |

Paritasnya 12/12: mengganti backend tidak mengubah jawaban. Itu syarat sebelum
vector store boleh dipakai.

### Demo filter (dari `eval_qdrant.py`)

```
Pertanyaan: Bagaimana cara melindungi token API?
Tanpa filter  -> faq_operasional.md#2 (faq_operasional.md)
Dengan filter -> produk.md#3 (sumber: ['produk.md'])
Dokumen di luar izin yang lolos: tidak ada
```

Lewat endpoint, filter yang tidak didukung **ditolak**, bukan diabaikan diam-diam
(itu akan jadi kebocoran data):

```powershell
# 200: hanya produk.md yang dipakai
@{ pertanyaan = "Bagaimana cara melindungi token API?";
   sumber_diizinkan = @("produk.md") } | ConvertTo-Json

# 400: filter + mode llm belum didukung
@{ pertanyaan = "..."; mode = "llm";
   sumber_diizinkan = @("produk.md") } | ConvertTo-Json
```

### Kenapa default tetap numpy

- Clone + jalankan tetap tanpa dependensi tambahan.
- Pada 25 chunk, ANN tidak memberi kecepatan yang berarti.
- Qdrant dipakai saat butuh **filter** atau saat korpus membesar.

Jalankan:

```powershell
python project-rag\ingest_qdrant.py     # isi vector store
python project-rag\eval_qdrant.py       # paritas + akurasi + filter
```

---

## Struktur

```
project-rag/
├── docs/                    # 4 dokumen sumber (SOP, keamanan, produk, FAQ)
├── rag/
│   ├── ingest.py            # chunking per judul + embedding + TF-IDF
│   ├── rag.py               # retrieval hybrid + penyusunan jawaban + sitasi
│   ├── generate.py          # generator LLM lokal (Ollama) + gerbang topik
│   ├── rerank.py            # reranker learning-to-rank (eksperimen, bukan default)
│   ├── vektor.py            # vector store Qdrant (mode lokal) + filter dokumen
│   └── serve.py             # endpoint HTTP /ask (ekstraktif / llm, numpy / qdrant)
├── storage/index.joblib     # index (dibuat ulang oleh ingest.py)
├── storage/qdrant/          # vector store (dibuat ulang oleh ingest_qdrant.py)
├── storage/pertanyaan_latih.json  # 36 pertanyaan latih reranker (ikut repo)
├── run_demo.py              # demo 6 pertanyaan
├── ingest_qdrant.py         # isi koleksi Qdrant dari index.joblib
├── eval.py                  # set pengembangan
├── eval_heldout.py          # set held-out pertama
├── eval_bersih.py           # set final, sekali jalan
├── eval_final.py            # set final kedua (10 soal, tanpa jebakan)
├── eval_llm.py              # bandingkan ekstraktif vs LLM di soal yang sama
├── eval_rerank.py           # bandingkan baseline vs reranker
├── eval_qdrant.py           # paritas numpy vs qdrant + uji filter dokumen
├── train_reranker.py        # buat data latih + latih reranker
└── README.md
```

---

## Cara pakai

```powershell
cd C:\Users\EliteBook\belajar-ai

# 1. Bangun index (sekali, atau setiap dokumen berubah)
python project-rag\rag\ingest.py

# 2. Demo
python project-rag\run_demo.py

# 3. Evaluasi
python project-rag\eval.py
python project-rag\eval_heldout.py
python project-rag\eval_bersih.py

# 4. Endpoint (mode ekstraktif, default)
python project-rag\rag\serve.py

# 5. Opsional: mode LLM lewat Ollama (butuh `ollama serve` + model terunduh)
ollama pull qwen2.5:1.5b
python project-rag\rag\serve.py     # lalu kirim {"mode": "llm"} di body
python project-rag\eval_llm.py      # bandingkan ekstraktif vs LLM

# 6. Eksperimen reranker (hasil negatif, lihat bagian di atas)
python project-rag\train_reranker.py --buat   # sekali, butuh Ollama
python project-rag\train_reranker.py
python project-rag\eval_rerank.py

# 7. Qdrant (vector store lokal + filter dokumen)
python project-rag\ingest_qdrant.py
python project-rag\eval_qdrant.py
```

Uji endpoint:

```powershell
$body = @{ pertanyaan = "Bagaimana cara melindungi token API?" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://localhost:8788/ask" -Method Post `
  -ContentType "application/json" -Body $body

# mode LLM (lebih lambat, ~15 detik/pertanyaan di CPU)
$body = @{ pertanyaan = "Bagaimana cara melindungi token API?"; mode = "llm" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://localhost:8788/ask" -Method Post `
  -ContentType "application/json" -Body $body
```

Contoh jawaban nyata:

```json
{
  "ok": true,
  "jawaban": "Bagaimana melindungi kredensial API?: Token dan URL Apps Script disimpan sebagai environment variable di server. Browser tidak pernah menerima nilai token...",
  "sitasi": [
    { "sumber": "faq_operasional.md", "bagian": "Bagaimana melindungi kredensial API?", "skor": 0.623 }
  ]
}
```

Pertanyaan di luar dokumen:

```json
{ "ok": true, "jawaban": "Maaf, informasi tersebut tidak ditemukan di dokumen yang tersedia.", "sitasi": [] }
```

---

## Keputusan desain yang bisa dijelaskan di interview

| Keputusan | Alasan |
|---|---|
| Chunk per **judul Markdown**, bukan potongan karakter | jawaban tidak terpotong di tengah kalimat; sitasi menunjuk bagian yang jelas |
| **Hybrid** embedding + TF-IDF | embedding untuk parafrase, TF-IDF untuk kode/angka |
| Embedding **statis** (model2vec, 256 dim, tanpa PyTorch) | jalan di laptop tanpa GPU; mudah diganti ke model lain |
| **Sitasi wajib** | mencegah halusinasi; pengguna bisa memverifikasi |
| **Ambang "tidak ditemukan"** | lebih baik menolak daripada mengarang |
| Jawaban **ekstraktif** dulu | membuktikan retrieval benar sebelum menambah generator |
| **Qdrant opsional**, numpy default | filter metadata sebelum skor; clone tetap jalan tanpa dependensi tambahan |

---

## Batasan

- **Mode default ekstraktif.** Jawaban = kutipan chunk teratas. Mode LLM ada,
  tapi (lihat benchmark di atas) belum lebih baik pada mesin ini.
- **Korpus kecil** (4 dokumen, 25 chunk). Angka di atas tidak otomatis berlaku
  untuk 10.000 dokumen.
- **Deteksi "tidak ditemukan" masih lemah** (0 dari 2 pada uji adversarial).
  Tiga pendekatan sudah dicoba: ambang coverage (0/2), hakim LLM (1/2),
  reranker learning-to-rank (0/2).
- **Access control per dokumen baru ada di backend Qdrant** (filter `sumber`).
  Backend numpy belum punya filter; mode LLM juga belum.
- Belum ada **streaming**, riwayat percakapan, atau evaluasi latency.

---

## Roadmap (urut, sesuai fase di lowongan)

1. **Model answerability** yang dilatih dari pertanyaan manusia — ini akar masalah
   penolakan. Reranker biasa sudah dicoba dan tidak menolong (lihat di atas).
2. **Groundedness check** untuk menolak jawaban yang tidak ada di konteks.
3. **Qdrant** sebagai vector store sungguhan — **sudah**: backend `qdrant`,
   paritas 12/12, filter dokumen lulus.
4. **PostgreSQL** untuk metadata & aturan hak akses (bukan sekadar daftar dokumen).
5. **Model 7B+ / GPU** untuk generator yang layak produksi.
6. **Agent read-only** + persetujuan manusia untuk aksi tulis.
7. **Red-team**: prompt injection, cross-document retrieval, data exfiltration.
