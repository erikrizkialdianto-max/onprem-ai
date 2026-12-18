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
  "versi": "0.10.0",
  "db": true,
  "qdrant": "lokal",
  "qdrant_siap": true,
  "acl": true
}
```

---

## POST /auth/login

```json
{ "email": "admin@onprem.local", "password": "kalimat-panjang-sekali" }
```

Respons 200:

```json
{
  "ok": true,
  "token": "…64 karakter…",
  "expires_at": "2026-12-07T18:00:00+00:00",
  "user": { "email": "admin@onprem.local", "role": "admin" }
}
```

401 bila email/password salah (pesan seragam). 429 bila melebihi 5
**kegagalan**/menit dari IP yang sama **atau** untuk akun yang sama (email
di-hash, lintas IP); login yang berhasil tidak menambah hitungan dan hanya
menghapus kegagalan pasangan (IP, akun) tersebut. Di belakang reverse
proxy, IP klien diambil dari `X-Forwarded-For`/`X-Real-IP` hanya bila
`TRUST_PROXY_HEADERS` aktif.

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
  "email": "staf@onprem.local",
  "role": "restricted",
  "tier": "restricted",
  "expires_at": "2026-12-07T18:00:00+00:00"
}
```

---

## GET /auth/sessions · DELETE /auth/sessions/{id}

Manajemen sesi milik sendiri (perangkat aktif). GET mengembalikan sesi
aktif: `id`, `created_at`, `expires_at`, `ip`, `user_agent`, dan `sesi_ini`
(token yang sedang dipakai). Hash token tidak pernah dikembalikan.
DELETE mencabut satu sesi; id milik pengguna lain atau yang sudah dicabut
mengembalikan 404 generik.

```json
{ "ok": true, "sesi": [{ "id": 11, "ip": "127.0.0.1", "sesi_ini": true }] }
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
      "pengguna": "staf@onprem.local",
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

---

## Aksi dan persetujuan

Semua endpoint aksi butuh Bearer token. Aksi dibuat berstatus `pending`; hanya
admin **lain** (bukan pemohon) yang boleh menyetujui atau menolak.

### POST /actions

```json
{
  "action_type": "buat_penawaran",
  "reason": "Toko minta penawaran PVC Board",
  "payload": {
    "pelanggan": {"nama": "Toko Sumber Makmur", "kontak": "0812"},
    "items": [{"nama": "PVC Board 12 mm", "qty": 2, "harga": 225000}],
    "diskon": 50000
  }
}
```

Tipe yang divalidasi saat diajukan: `buat_penawaran`,
`jadwalkan_kunjungan`, `kirim_webhook`. Payload salah = **400** (tidak masuk
antrean). Tipe lain tetap diterima sebagai catatan `pending`.

`jadwalkan_kunjungan` menerima `mulai` ISO-8601 dengan zona waktu, `durasi_menit`
15-480, `lokasi`, `catatan`. `kirim_webhook` menerima `url`, `event`, dan
`data`; URL wajib ada di `OUTBOUND_WEBHOOK_ALLOWLIST` dan secret minimal 16
karakter, jika tidak = **400**.

### GET /actions

Query `status` (`pending`/`approved`/`rejected`). Admin/approver melihat
semua aksi tenant-nya; role lain hanya melihat aksi yang ia ajukan.

### GET /actions/{id}

Mengembalikan aksi + `artefak` (`penawaran`, `jadwal`, `webhook`). Admin,
approver, atau pemohon saja.

### POST /leads/intake

Endpoint baru: klasifikasi lead otomatis dan buat aksi `pending` sesuai label.

- **Label yang dihasilkan**: `closing`, `follow_up`, `harga`, `kompetitor`, `tidak_minat`
- **Payload opsional**: sesuai label (untuk `harga` akan otomatis membuat `buat_penawaran` dengan payload contoh)
- **Respons**: meliputi `klasifikasi`, `aksi` (status pending), `contoh`, dan `catatan`

Contoh request:
```bash
curl -X POST http://127.0.0.1:8788/leads/intake \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"teks":"Owner minta pricelist dikirim minggu depan"}'
```

Respons contoh:
```json
{
  "ok": true,
  "klasifikasi": "harga",
  "aksi": {
    "id": 42,
    "status": "pending",
    "action_type": "buat_penawaran",
    "payload": {
      "pelanggan": {"nama": "Pelanggan Baru", "kontak": "0812"},
      "items": [{"nama": "Produk Umum", "qty": 1, "harga": 100000}]
    }
  },
  "contoh": "Penawaran produk",
  "catatan": "Lead diklasifikasikan sebagai 'harga'. Aksi berstatus pending; admin/approver lain harus menyetujui sebelum PDF/jadwal dibuat."
}
```

### POST /actions/{id}/approve

Body `{"note": "..."}`. Hanya admin/approver lain (bukan pemohon).
Untuk aksi outbound, respons memuat
`aksi.eksekusi`:

```json
{
  "ok": true,
  "aksi": {
    "id": 12,
    "status": "approved",
    "executed_at": "2026-12-10T03:12:44+00:00",
    "execution_note": "penawaran QUO-20261210-000012 dibuat (ab12cd34ef56)",
    "eksekusi": {
      "status": "executed",
      "action_type": "buat_penawaran",
      "artefak": {
        "jenis": "penawaran",
        "nomor": "QUO-20261210-000012",
        "path": ".../storage/outbound/penawaran-12.pdf",
        "sha256": "...",
        "total": 400000
      }
    }
  }
}
```

`eksekusi.status` bisa `executed`, `idempoten`, atau `gagal`. Kegagalan tidak
membatalkan approval; alasannya disimpan di `execution_note`.

### POST /actions/{id}/reject

Body `{"note": "..."}`. Hanya admin/approver lain (bukan pemohon).

### POST /actions/{id}/execute

Admin/approver. Retry manual untuk aksi outbound berstatus `approved`
yang belum `executed_at`. Idempoten: artefak yang sudah ada tidak dibuat ulang.

### GET /actions/{id}/penawaran

Unduh PDF penawaran (`application/pdf`). **404** bila belum dibuat, **410** bila
berkas hilang dari disk.

### GET /actions/{id}/jadwal

Unduh berkas `.ics` (`text/calendar`).

### GET /notifications

Inbox polling: deviasi terbuka, aksi milik sendiri, dan (untuk admin) aksi yang
menunggu persetujuan.
