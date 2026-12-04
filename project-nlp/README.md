# Project NLP — Auto-tag Catatan Kunjungan BD

Modul pertama untuk mengubah proyek **BD Workspace** dari sekadar dashboard
menjadi sistem berbasis AI.

Tujuan: setiap catatan kunjungan sales otomatis diberi label, sehingga manajer
tidak perlu membaca ratusan catatan satu per satu.

---

## Taksonomi label

| Label | Arti | Tindakan |
|---|---|---|
| `closing` | Sudah/akan order | Kirim barang, buat invoice |
| `follow_up` | Perlu ditindaklanjuti | Jadwalkan kunjungan / kirim pricelist |
| `harga` | Keberatan harga / margin / diskon | Eskalasi ke manajemen harga |
| `kompetitor` | Terikat/terpengaruh pesaing | Susun strategi perebutan |
| `tidak_minat` | Menolak / tidak bisa dihubungi | Keluarkan dari pipeline aktif |

---

## Hasil

Dataset: **85 baris** (10 catatan asli dari API + 75 contoh sintetis).

```
Akurasi data uji (25%) : 72.7%
Macro F1               : 0.73
Cross-validation 5-fold: 0.732 (+/- 0.156)
```

Contoh prediksi:

```
Owner minta pricelist dikirim minggu depan      -> follow_up  (67%)
Sudah closing order 2 palet hari ini            -> closing    (72%)
Harga terlalu mahal minta turun                 -> harga      (74%)
Toko masih kontrak dengan supplier lama         -> kompetitor (66%)
Pemilik tidak minat dan menolak ditemui         -> tidak_minat(80%)
```

### Jujur soal angka ini

- **Bukan 100%** — dan itu bagus. Model diuji dengan data yang belum pernah dilihat.
- **75 dari 85 baris adalah data sintetis** buatan saya untuk mengajar. Angka di atas
  belum bisa diklaim sebagai performa produksi.
- Untuk angka yang layak masuk CV, ganti data sintetis dengan **minimal 300–500
  catatan asli** yang dilabeli manual.
- F1 terendah ada di `follow_up` vs `harga` karena kalimat "minta diskon" dan
  "minta pricelist" memang mirip secara kata.

---

## Struktur

```
project-nlp/
├── data/
│   ├── catatan_kunjungan.csv   # dataset berlabel (teks,label)
│   └── visits_asli.json        # 10 catatan asli dari API proyek
├── models/
│   └── model_nlp.joblib        # model hasil latihan
├── train.py                    # latih + evaluasi
├── predict.py                  # prediksi 1 teks
├── serve.py                    # endpoint HTTP /predict
├── api/
│   └── ai.js                   # contoh serverless Vercel (proxy)
└── README.md
```

---

## Cara pakai

```powershell
cd C:\Users\EliteBook\belajar-ai

# 1. Latih & lihat metrik
python project-nlp\train.py

# 2. Prediksi satu teks
python project-nlp\predict.py "owner minta diskon tambahan"

# 3. Jalankan endpoint
python project-nlp\serve.py
# lalu POST http://localhost:8787/predict  {"teks":"..."}
```

Contoh uji endpoint:

```powershell
$body = @{ teks = "toko masih kontrak supplier lama" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://localhost:8787/predict" -Method Post `
  -ContentType "application/json" -Body $body
```

Hasil:

```json
{
  "ok": true,
  "label": "kompetitor",
  "probabilitas": { "kompetitor": 0.66, "harga": 0.09, "...": "..." }
}
```

---

## Cara menyambung ke dashboard BD Workspace

1. **Deploy `serve.py`** ke layanan Python (Railway / Render / Fly.io / VPS).
2. **Salin `api/ai.js`** ke folder `api/` proyek BD Workspace.
3. **Set Environment Variable** di Vercel:
   ```
   AI_SERVICE_URL = https://alamat-service-python-kamu
   ```
4. Di frontend, panggil:
   ```js
   const r = await fetch('/api/ai', {
     method: 'POST',
     headers: { 'Content-Type': 'application/json' },
     body: JSON.stringify({ teks: catatan })
   });
   const { label, probabilitas } = await r.json();
   ```

Token dan URL service tetap di server — browser tidak pernah menerimanya.

---

## Batasan

- Model hanya paham pola kata, **bukan makna** sebenarnya.
- Kata baru yang tidak ada di data latih dianggap netral.
- Bahasa campuran (Indonesia + istilah lokal) belum diuji.
- Tidak menangani sarkasme atau negasi ganda dengan baik.

## Langkah berikutnya

1. Kumpulkan 300+ catatan asli, labeli manual.
2. Bandingkan dengan pendekatan embedding (IndoBERT / model kalimat).
3. Tambahkan `confidence threshold`: kalau keyakinan < 60%, tandai "perlu review manusia".
4. Lanjut ke **Langkah 2**: prediksi repeat order (ML tabular).
