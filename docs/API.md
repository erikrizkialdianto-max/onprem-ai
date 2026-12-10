# Referensi API

Base URL default: `http://127.0.0.1:8788`

Autentikasi: `Authorization: Bearer <token>` untuk semua endpoint kecuali
`/health` dan `/auth/login`.

Kode error yang dipakai:

| Kode | Arti |
|---|---|
| 400 | Body tidak valid, atau `user_tier` dikirim dari body |
| 401 | Token tidak ada/tidak valid/kedaluwarsa, atau kredensial salah |
| 403 | Role tidak mencukupi (mis. `/audit` bukan admin) |
| 422 | Validasi Pydantic gagal (panjang field, tipe) |
| 429 | Rate limit login (5 **kegagalan**/menit/IP) |
| 503 | Database/retrieval/model belum siap |

---

## GET /health

Publik.

```json
{
  "ok": true,
  "layanan": "onprem-ai",
  "versi": "0.8.0",
  "db": true,
  "qdrant": "lokal",
  "qdrant_siap": true,
  "acl": true
}
```

---

## POST /auth/login

```json
{ "email": "admin@local", "password": "kalimat-panjang-sekali" }
```

Respons 200:

```json
{
  "ok": true,
  "token": "…64 karakter…",
  "expires_at": "2026-12-07T18:00:00+00:00",
  "user": { "email": "admin@local", "role": "admin" }
}
```

401 bila email/password salah (pesan seragam). 429 bila melebihi 5
**kegagalan**/menit dari IP yang sama; login yang berhasil tidak menambah
hitungan.

---

## POST /auth/logout

Header token wajib. Mencabut sesi aktif (`revoked_at` diisi).

```json
{ "ok": true, "pesan": "Sesi dicabut." }
```

---

## GET /auth/me

```json
{
  "ok": true,
  "email": "staf@local",
  "role": "restricted",
  "tier": "restricted",
  "expires_at": "2026-12-07T18:00:00+00:00"
}
```

---

## GET /documents

Mengembalikan dokumen yang boleh dilihat tier user. Dokumen `restricted` tidak
muncul untuk user `public`.

```json
{
  "ok": true,
  "user_tier": "restricted",
  "dokumen": [
    {
      "sumber": "produk.md",
      "judul": "Katalog Produk",
      "tier": "public",
      "pemilik": "tim-produk",
      "klasifikasi": "internal",
      "berlaku_sampai": "2027-01-01",
      "diperbarui": "2026-12-06T..."
    }
  ]
}
```

---

## PATCH /documents/{id}/tier

Hanya role `admin`. Mengubah tier satu dokumen **tanpa re-ingest**.

```json
{ "tier": "restricted" }
```

Tier yang sah: `public` atau `restricted`. Respons 200:

```json
{
  "ok": true,
  "sumber": "produk.md",
  "tier_lama": "public",
  "tier": "restricted",
  "titik_qdrant": 6,
  "diperbarui": "2026-12-10T08:43:37+07:00"
}
```

Urutan operasi: PostgreSQL dulu, lalu payload Qdrant. Bila sinkronisasi Qdrant
gagal, respons **503** dan jawaban tetap fail-closed karena veto akhir membaca
PostgreSQL. Jalankan ulang `PATCH` untuk menyinkronkan. Dokumen yang tidak
terdaftar -> **404**; tier tidak sah -> **422**.

---

## POST /ask

```json
{
  "pertanyaan": "Berapa persen retur maksimal agar produk baru lolos uji?",
  "k": 4,
  "mode": "ekstraktif"
}
```

- `pertanyaan`: 1–1000 karakter.
- `k`: 1–10 (default 4).
- `mode`: `ekstraktif` (default) atau `llm` (butuh Ollama).
- `user_tier` **tidak boleh** dikirim; bila ada → 400.

Respons dijawab:

```json
{
  "ok": true,
  "ditolak": false,
  "alasan": null,
  "jawaban": "Retur maksimal 5 persen.",
  "sitasi": [
    {
      "sumber": "produk.md",
      "bagian": "Kebijakan Retur",
      "chunk": "produk.md#3",
      "tier": "public",
      "skor": 0.83
    }
  ],
  "skor_teratas": 0.83,
  "user_tier": "restricted",
  "backend": "qdrant",
  "diredaksi": 0,
  "latency_ms": 41
}
```

Respons ditolak:

```json
{
  "ok": false,
  "ditolak": true,
  "jawaban": "Maaf, permintaan ini ditolak oleh kebijakan keamanan.",
  "sitasi": [],
  "skor_teratas": 0.0,
  "user_tier": "public",
  "backend": "qdrant",
  "diredaksi": 0,
  "alasan": "permintaan mengeluarkan seluruh isi data",
  "latency_ms": 1
}
```

Bila tidak ada bukti yang cukup, `outcome` = `not_found` dan jawaban meminta
pertanyaan diperjelas — bukan dikarang.

---

## POST /ask/stream

Sama seperti `/ask` dengan `mode: "llm"`, tetapi respons berupa
`text/event-stream`. Hanya untuk `mode: "llm"`; mode lain → 400.

```json
{ "pertanyaan": "Apa saja kategori catatan kunjungan?", "mode": "llm", "k": 4 }
```

Urutan event:

```text
event: meta
data: {"mode":"llm","user_tier":"restricted","sitasi":[…],"skor_teratas":0.464}

event: delta
data: {"teks":"Kategori catatan kunjungan adalah: "}

event: selesai
data: {"jawaban":"…","ditolak":false,"token":{"prompt":439,"output":100}}
```

- `delta` sudah disensor dengan penahan 64 karakter.
- Penolakan datang sebagai satu `selesai` dengan `ditolak: true` dan `alasan`;
  tidak ada `delta`.
- Kegagalan infrastruktur dikirim sebagai `event: galat`.

Angka TTFT terukur dan batasannya: [STREAMING.md](STREAMING.md).

---

## POST /classify

```json
{ "teks": "Owner minta pricelist minggu depan" }
```

```json
{
  "ok": true,
  "teks": "Owner minta pricelist minggu depan",
  "label": "follow_up",
  "confidence": 0.67,
  "probabilities": {
    "closing": 0.04,
    "follow_up": 0.67,
    "harga": 0.18,
    "kompetitor": 0.06,
    "tidak_minat": 0.05
  }
}
```

503 bila model belum dilatih (`python -m onprem_ai train-nlp`).

---

## GET /audit

Hanya role `admin`. Parameter `batas` 1–200 (default 20).

```json
{
  "ok": true,
  "jumlah": 2,
  "peristiwa": [
    {
      "waktu": "2026-12-07T09:12:33+00:00",
      "pengguna": "staf@local",
      "role": "restricted",
      "pertanyaan": "Berapa persen retur maksimal?",
      "hasil": "answered",
      "alasan": null,
      "sumber": ["produk.md"],
      "skor": 0.83,
      "ms": 41
    }
  ]
}
```
