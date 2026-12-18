# Operasi

## Prasyarat

| Komponen | Versi | Catatan |
|---|---|---|
| Python | 3.12+ | Diuji di 3.14.7 Windows |
| PostgreSQL | 15+ | Diuji di 17.12 portable |
| Qdrant | opsional | Mode lokal (tanpa server) atau container |
| Ollama | opsional | Hanya untuk `mode: "llm"` |

## Instalasi awal

```powershell
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
# edit DATABASE_URL
python -m onprem_ai db migrate
python -m onprem_ai ingest
python -m onprem_ai train-nlp
python -m onprem_ai user create --email admin@onprem.local --role admin
```

Perintah `db migrate` idempoten: aman dijalankan berulang. Ia membuat skema dan
mengisi metadata `document` dari front-matter dokumen di `data/docs/`.

## Menjalankan layanan

```powershell
# foreground
python -m onprem_ai serve

# cek kesehatan
curl http://127.0.0.1:8788/health
```

API menolak start bila `DATABASE_URL` kosong atau PostgreSQL tidak bisa
dihubungi. Ini disengaja: menjalankan tanpa DB berarti tanpa ACL dan audit.

### Stack Docker lengkap (profil full)

```powershell
Copy-Item .env.example .env   # ganti semua secret contoh
docker compose --profile full up -d --build
docker compose --profile full ps
curl http://127.0.0.1:8788/health
```

Profil ini menjalankan API dari `Dockerfile` (pengguna non-root, dependensi
dari `uv.lock`) di samping PostgreSQL dan Qdrant. Direktori `data/` dipasang
read-only dan `storage/` persisten lokal. Sebelum API dipakai, jalankan
migrasi, ingest, latih NLP, dan buat akun melalui container bila database
masih kosong:

```powershell
docker compose exec api python -m onprem_ai db migrate
docker compose exec api python -m onprem_ai ingest --qdrant --paksa
docker compose exec api python -m onprem_ai train-nlp
docker compose exec api python -m onprem_ai user create --email admin@onprem.local --role admin
```

### Sebagai layanan Windows (NSSM)

```powershell
nssm install OnPremAI "C:\Python\python.exe" "-m onprem_ai serve"
nssm set OnPremAI AppDirectory "C:\path\ke\repo"
nssm set OnPremAI AppEnvironmentExtra DATABASE_URL=postgresql://...
nssm start OnPremAI
```

Belum ada unit systemd yang diuji; contoh di atas adalah target operasional.

### MCP server untuk agen lokal

MCP server memakai service layer yang sama dengan API. Transport default stdio
(tanpa port HTTP baru); HTTP tersedia untuk agen terpisah proses:

```powershell
python -m onprem_ai mcp        # stdio; atau onprem-ai-mcp
python -m onprem_ai mcp --transport streamable-http --host 127.0.0.1 --port 8799
```

Rate limit per token diatur lewat `MCP_RATE_PER_MINUTE` (default 60) dan
`MCP_RATE_BURST` (default 20). Saldo disimpan di tabel PostgreSQL
`rate_limit_bucket` sehingga berlaku lintas worker; jalankan `db migrate`
setelah upgrade. Jangan expose port HTTP MCP ke internet publik.

Syaratnya sama dengan API: `DATABASE_URL` hidup dan Qdrant berisi index. Token
diambil dari `POST /auth/login` dan dikirim sebagai argumen tool; tier tetap
berasal dari token. Tool `propose_automated_action` hanya menulis antrean
`pending`, tidak mengeksekusi aksi.

Dengan Qdrant lokal, `storage/qdrant` hanya bisa dibuka satu proses. Hentikan
`serve` sebelum menjalankan MCP, atau set `QDRANT_URL` ke Qdrant server. Proses
MCP menutup Qdrant saat keluar, tetapi Ctrl+C mendadak tetap bisa meninggalkan
lock sampai proses benar-benar berhenti.

### Aksi outbound (penawaran, jadwal, webhook)

Aksi outbound hanya berjalan setelah admin **lain** menyetujui. Artefak ditulis
ke `OUTBOUND_DIR` (default `storage/outbound`):

| Aksi | Berkas | Database |
|---|---|---|
| `buat_penawaran` | `penawaran-<id>.pdf` | `quotation` (nomor, total, sha256) |
| `jadwalkan_kunjungan` | `kunjungan-<id>.ics` | `appointment` (slot unik) |
| `kirim_webhook` | - | `outbound_delivery` (status, attempts, signature) |

Konfigurasi webhook di `.env`/environment:

```dotenv
OUTBOUND_WEBHOOK_ALLOWLIST=https://crm.contoh.id
OUTBOUND_WEBHOOK_SECRET=minimal-16-karakter-acak
OUTBOUND_TIMEOUT_SECONDS=5
COMPANY_NAME=Toko Bahan Bangunan
COMPANY_ADDRESS=Jl. Contoh No. 1
COMPANY_PHONE=021-000000
```

Allowlist kosong = webhook mati. Jangan memakai `http` untuk host non-loopback.
Restart API setelah mengubah environment.

Memeriksa dan mengambil artefak:

```powershell
curl http://127.0.0.1:8788/actions/12 -H "Authorization: Bearer <token>"
curl -o penawaran.pdf http://127.0.0.1:8788/actions/12/penawaran `
  -H "Authorization: Bearer <token>"
curl -o kunjungan.ics http://127.0.0.1:8788/actions/12/jadwal `
  -H "Authorization: Bearer <token>"
```

Bila `eksekusi.status` = `gagal`, approval tetap sah. Baca
`execution_note`, perbaiki penyebabnya (mis. slot bentrok atau host webhook
mati), lalu:

```powershell
curl -X POST http://127.0.0.1:8788/actions/12/execute `
  -H "Authorization: Bearer <token-admin-atau-approver>"
```

Perintah ini idempoten: PDF/ICS/webhook yang sudah ada tidak dibuat ulang.

## Mengubah dokumen

1. Tambah/ubah file di `data/docs/*.md` (sertakan front-matter tier).
2. `python -m onprem_ai db migrate` — memperbarui metadata `document`.
3. `python -m onprem_ai ingest --qdrant --paksa` — membangun ulang index.

Tanpa langkah 2, dokumen baru **tidak terdaftar** dan otomatis dianggap
`restricted` (fail-closed).

### Mengubah tier tanpa re-ingest

Untuk memindahkan dokumen yang sudah ter-ingest (mis. `public` → `restricted`),
tidak perlu membangun ulang embedding:

```powershell
# login sebagai admin, lalu:
curl -X PATCH http://127.0.0.1:8788/documents/produk.md/tier `
  -H "Authorization: Bearer <token>" `
  -H "Content-Type: application/json" `
  -d '{"tier":"restricted"}'
```

Endpoint memperbarui `document.access_tier` lebih dulu, lalu payload Qdrant
untuk semua chunk dokumen itu, dan mencatat riwayat di `document_tier_change`.
Kalau sinkronisasi Qdrant gagal, respons 503 dan jawaban tetap fail-closed
lewat veto akhir PostgreSQL; ulangi `PATCH` untuk menyinkronkan.

## Backup dan restore

Untuk stack Compose (disarankan), backup dibuat di dalam container lalu
disalin ke `backups/` di host dan diverifikasi dengan `pg_restore -l`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\backup_postgres.ps1
powershell -ExecutionPolicy Bypass -File scripts\restore_postgres.ps1 `
    -File backups\onprem_ai_YYYYMMDD-HHMMSS.dump
```

Restore meminta ketik `RESTORE` dan menghentikan API profil `full` lebih
dulu. Sesudah restore, jalankan `db migrate` lalu hidupkan API lagi.

Untuk PostgreSQL host langsung, perintah lama tetap berlaku:

```powershell
& "C:\pgsql\bin\pg_dump.exe" -Fc -d "postgresql://onprem:***@127.0.0.1:5432/onprem_ai" `
    -f "backup\onprem_ai_$(Get-Date -Format yyyyMMdd_HHmm).dump"

& "C:\pgsql\bin\pg_restore.exe" -d "postgresql://onprem:***@127.0.0.1:5432/onprem_ai" `
    --clean --if-exists "backup\onprem_ai_20261207_0900.dump"
```

Yang perlu dibackup:

| Data | Lokasi | Bisa dibangun ulang? |
|---|---|---|
| User, sesi, audit, metadata dokumen | PostgreSQL | Tidak (audit tidak) |
| Index retrieval numpy | `storage/index.joblib` | Ya (`ingest`) |
| Koleksi Qdrant | `storage/qdrant/` atau volume | Ya (`ingest --qdrant`) |
| Model NLP | `storage/models/model_nlp.joblib` | Ya (`train-nlp`) |
| Dokumen sumber | `data/docs/` | Tidak — masuk repo |
| PDF/ICS outbound | `storage/outbound/` | Tidak — buat ulang lewat retry bila data pelanggan masih ada |

Uji restore secara berkala. Backup yang belum pernah direstore belum terbukti.

## Perawatan rutin

```powershell
# nonaktifkan akun (mencabut semua sesi)
python -m onprem_ai user disable --email staf@onprem.local

# ganti password (mencabut semua sesi)
python -m onprem_ai user password --email staf@onprem.local

# daftar akun
python -m onprem_ai user list
```

Retensi audit adalah dry-run secara default. Tambahkan `--apply` hanya
setelah jumlah kandidat diperiksa:

```powershell
python -m onprem_ai maintenance audit-retention             # hitung saja
python -m onprem_ai maintenance audit-retention --apply     # hapus
python -m onprem_ai maintenance audit-retention --days 180 --tenant contoh
```

Retensi default dibaca dari `AUDIT_RETENTION_DAYS` (default 365).
Perawatan gabungan (rekonsiliasi tier + retensi) tersedia di:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\maintenance.ps1
powershell -ExecutionPolicy Bypass -File scripts\maintenance.ps1 -FixTier -ApplyRetention

# pasang sebagai tugas harian Windows (02:15)
powershell -ExecutionPolicy Bypass -File scripts\install-maintenance-task.ps1
```

Pembersihan sesi kedaluwarsa/dicabut yang basi memakai perintah yang sama
(dry-run secara default; sesi aktif tidak pernah tersentuh):

```powershell
python -m onprem_ai maintenance session-retention             # hitung saja
python -m onprem_ai maintenance session-retention --apply     # hapus
python -m onprem_ai maintenance session-retention --days 30 --apply
```

## Checklist rilis

1. `powershell -File scripts\verify.ps1` — semua lulus.
2. `python scripts\eval_bersih.py` — angka tidak berubah tanpa alasan yang
   dicatat di CHANGELOG.
3. `python scripts\eval_rag_large.py --split dev` — gerbang dev hijau. Jalankan
   `--split heldout` **hanya setelah** penyetelan selesai; jangan menyetel ulang
   dari hasilnya.
4. `python scripts\eval_redteam.py` — 12/12.
5. Perbarui `CHANGELOG.md` dan versi di `pyproject.toml` + `__init__.py`.
6. Commit dengan format Conventional Commits, tag `vX.Y.Z`.
7. Uji restore backup terakhir di database sementara.

## Troubleshooting

| Gejala | Penyebab umum | Tindakan |
|---|---|---|
| `DATABASE_URL wajib diisi` | `.env` tidak ada / salah path | Salin `.env.example`, jalankan dari root repo |
| `PostgreSQL tidak bisa dihubungi` | Server mati, port salah | `pg_ctl status`, cek `listen_addresses`, port 5432 |
| `/ask` 503 | Index belum dibangun | `python -m onprem_ai ingest` |
| `/classify` 503 | Model belum dilatih | `python -m onprem_ai train-nlp` |
| Qdrant "already locked" | Proses lain masih memakai direktori | Tutup proses, hapus `storage/qdrant/.lock` |
| Login 429 saat uji | Rate limit 5 kegagalan/menit per IP dan per akun | Tunggu 60 detik, atau hapus riwayat pasangan IP/akun: `python -c "from onprem_ai.db import repository; repository.hapus_gagal_login(\"127.0.0.1\", \"staf@onprem.local\")"` (tanpa email = semua baris IP) |
| Port 8788 tertahan | Proses lama belum mati | `Get-NetTCPConnection -LocalPort 8788` lalu hentikan PID |
