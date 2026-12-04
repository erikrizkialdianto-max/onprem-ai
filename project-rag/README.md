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

**Perbaikan yang benar (belum dikerjakan):**
- cross-encoder reranker, atau
- LLM judge: "apakah konteks ini cukup untuk menjawab?" sebelum menjawab.

---

## Struktur

```
project-rag/
├── docs/                    # 4 dokumen sumber (SOP, keamanan, produk, FAQ)
├── rag/
│   ├── ingest.py            # chunking per judul + embedding + TF-IDF
│   ├── rag.py               # retrieval hybrid + penyusunan jawaban + sitasi
│   └── serve.py             # endpoint HTTP /ask
├── storage/index.joblib     # index (dibuat ulang oleh ingest.py)
├── run_demo.py              # demo 6 pertanyaan
├── eval.py                  # set pengembangan
├── eval_heldout.py          # set held-out pertama
├── eval_bersih.py           # set final, sekali jalan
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

# 4. Endpoint
python project-rag\rag\serve.py
```

Uji endpoint:

```powershell
$body = @{ pertanyaan = "Bagaimana cara melindungi token API?" } | ConvertTo-Json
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

---

## Batasan

- **Belum ada LLM.** Jawaban = kutipan chunk teratas, bukan kalimat yang
  dihasilkan. Ini disengaja: generator tidak akan menolong kalau retrieval salah.
- **Korpus kecil** (4 dokumen, 25 chunk). Angka di atas tidak otomatis berlaku
  untuk 10.000 dokumen.
- **Deteksi "tidak ditemukan" masih lemah** (0 dari 2 pada uji adversarial).
- Belum ada **access control per dokumen** (semua dokumen setara).
- Belum ada **streaming**, riwayat percakapan, atau evaluasi latency.

---

## Roadmap (urut, sesuai fase di lowongan)

1. **Cross-encoder / LLM judge** untuk menolak pertanyaan yang tidak terjawab.
2. **Qdrant** sebagai vector store sungguhan (menggantikan matriks numpy).
3. **PostgreSQL** untuk metadata + filter hak akses per dokumen.
4. **Generator LLM lokal** (llama.cpp / Ollama) dengan prompt yang mewajibkan sitasi.
5. **Agent read-only** + persetujuan manusia untuk aksi tulis.
6. **Red-team**: prompt injection, cross-document retrieval, data exfiltration.
