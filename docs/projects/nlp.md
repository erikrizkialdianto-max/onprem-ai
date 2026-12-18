# Modul NLP - Auto-tag Catatan Kunjungan

> **Catatan:** dokumen ini snapshot pengembangan awal. Status terkini ada di
> `README.md`.

Modul NLP menambahkan lapisan klasifikasi otomatis ke data kunjungan sales.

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
- **75 dari 85 baris adalah data sintetis** untuk pengujian. Angka di atas
  belum bisa diklaim sebagai performa produksi.
- Untuk angka yang layak diklaim sebagai performa produksi, ganti data sintetis
  dengan **minimal 300-500 catatan asli** yang dilabeli manual.
- F1 terendah ada di `follow_up` vs `harga` karena kalimat "minta diskon" dan
  "minta pricelist" memang mirip secara kata.

---

## Struktur

```
src/onprem_ai/nlp/
├── model.py                    # muat model + inference
├── train.py                    # latih + evaluasi
└── predict.py                  # prediksi 1 teks (CLI)

data/datasets/
├── catatan_kunjungan.csv       # dataset berlabel (teks,label)
└── visits_asli.json            # 10 catatan asli dari API proyek

storage/models/model_nlp.joblib # hasil latihan (di-gitignore)
```

---

## Cara pakai

```powershell
cd C:\Users\EliteBook\onprem-ai

# 1. Latih & lihat metrik
python -m onprem_ai train-nlp

# 2. Prediksi satu teks
python -m onprem_ai predict "owner minta diskon tambahan"

# 3. Jalankan API (endpoint /classify butuh token)
python -m onprem_ai serve
```

Contoh uji endpoint:

```powershell
$login = Invoke-RestMethod -Uri "http://127.0.0.1:8788/auth/login" -Method Post `
  -ContentType "application/json" `
  -Body (@{ email = "staf@onprem.local"; password = "..." } | ConvertTo-Json)
$headers = @{ Authorization = "Bearer $($login.token)" }

$body = @{ teks = "toko masih kontrak supplier lama" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://127.0.0.1:8788/classify" -Method Post `
  -Headers $headers -ContentType "application/json" -Body $body
```

Hasil:

```json
{
  "ok": true,
  "teks": "toko masih kontrak supplier lama",
  "label": "kompetitor",
  "confidence": 0.66,
  "probabilities": { "kompetitor": 0.66, "harga": 0.09, "...": "..." }
}
```

---

## Integrasi dari aplikasi lain

API berjalan di jaringan internal; aplikasi pemanggil memakai endpoint
`POST /classify` dengan token Bearer. Tidak ada proxy cloud: catatan kunjungan
tidak perlu keluar dari jaringan.

```js
const r = await fetch("http://127.0.0.1:8788/classify", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    Authorization: "Bearer " + token,
  },
  body: JSON.stringify({ teks: catatan }),
});
const { label, probabilities } = await r.json();
```

Token disimpan di server pemanggil, bukan di browser pengguna akhir.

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
