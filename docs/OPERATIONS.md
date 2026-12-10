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
python -m onprem_ai user create --email admin@local --role admin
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

### Sebagai layanan Windows (NSSM)

```powershell
nssm install OnPremAI "C:\Python\python.exe" "-m onprem_ai serve"
nssm set OnPremAI AppDirectory "C:\path\ke\repo"
nssm set OnPremAI AppEnvironmentExtra DATABASE_URL=postgresql://...
nssm start OnPremAI
```

Belum ada unit systemd yang diuji; contoh di atas adalah target operasional.

### MCP server untuk agen lokal

MCP server memakai service layer yang sama dengan API, tanpa port HTTP baru:

```powershell
python -m onprem_ai mcp        # stdio; atau onprem-ai-mcp
```

Syaratnya sama dengan API: `DATABASE_URL` hidup dan Qdrant berisi index. Token
diambil dari `POST /auth/login` dan dikirim sebagai argumen tool; tier tetap
berasal dari token. Tool `propose_automated_action` hanya menulis antrean
`pending`, tidak mengeksekusi aksi.

Dengan Qdrant lokal, `storage/qdrant` hanya bisa dibuka satu proses. Hentikan
`serve` sebelum menjalankan MCP, atau set `QDRANT_URL` ke Qdrant server. Proses
MCP menutup Qdrant saat keluar, tetapi Ctrl+C mendadak tetap bisa meninggalkan
lock sampai proses benar-benar berhenti.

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

```powershell
# backup
& "C:\pgsql\bin\pg_dump.exe" -Fc -d "postgresql://onprem:***@127.0.0.1:5432/onprem_ai" `
    -f "backup\onprem_ai_$(Get-Date -Format yyyyMMdd_HHmm).dump"

# restore ke database kosong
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

Uji restore secara berkala. Backup yang belum pernah direstore belum terbukti.

## Perawatan rutin

```powershell
# nonaktifkan akun (mencabut semua sesi)
python -m onprem_ai user disable --email staf@local

# ganti password (mencabut semua sesi)
python -m onprem_ai user password --email staf@local

# daftar akun
python -m onprem_ai user list
```

Pembersihan data lama (jalankan manual, sadar konsekuensinya):

```sql
DELETE FROM user_session
WHERE expires_at < now() - interval '30 days'
   OR revoked_at < now() - interval '30 days';

-- sesuaikan retensi audit dengan kebijakan organisasi
DELETE FROM audit_event WHERE ts < now() - interval '365 days';
```

## Checklist rilis

1. `powershell -File scripts\verify.ps1` — semua lulus.
2. `python scripts\eval_bersih.py` — angka tidak berubah tanpa alasan yang
   dicatat di CHANGELOG.
3. `python scripts\eval_redteam.py` — 11/11.
4. Perbarui `CHANGELOG.md` dan versi di `pyproject.toml` + `__init__.py`.
5. Commit dengan format Conventional Commits, tag `vX.Y.Z`.
6. Uji restore backup terakhir di database sementara.

## Troubleshooting

| Gejala | Penyebab umum | Tindakan |
|---|---|---|
| `DATABASE_URL wajib diisi` | `.env` tidak ada / salah path | Salin `.env.example`, jalankan dari root repo |
| `PostgreSQL tidak bisa dihubungi` | Server mati, port salah | `pg_ctl status`, cek `listen_addresses`, port 5432 |
| `/ask` 503 | Index belum dibangun | `python -m onprem_ai ingest` |
| `/classify` 503 | Model belum dilatih | `python -m onprem_ai train-nlp` |
| Qdrant "already locked" | Proses lain masih memakai direktori | Tutup proses, hapus `storage/qdrant/.lock` |
| Login 429 saat uji | Rate limit 5 kegagalan/menit per IP | Tunggu 60 detik, atau hapus riwayat IP: `python -c "from onprem_ai.db import repository; repository.hapus_gagal_login(\"127.0.0.1\")"` |
| Port 8788 tertahan | Proses lama belum mati | `Get-NetTCPConnection -LocalPort 8788` lalu hentikan PID |
