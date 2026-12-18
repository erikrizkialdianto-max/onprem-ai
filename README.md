# On-Prem AI

**Executive Summary (English):**
On-Prem AI is a fully self-contained document assistant running entirely on-premise. It answers questions from SOPs, safety policies, product catalogs, and FAQs with citations, tier-based access control (public/restricted/admin), and full audit logging. No data, questions, or credentials are sent to third-party APIs. It uses static 256-dimensional embeddings + TF-IDF (CPU-only, zero-cloud) and is designed to replace manual searching through shared drives with a single endpoint, measured answers, and access guarantees independent of user honesty. Key capabilities: MCP Server (stdio/streamable-http) for agent tooling (Claude Desktop, OpenCode), lead/message classification into 5 categories (closing/follow_up/harga/kompetitor/tidak_minat), and human-in-the-loop outbound workflows: PDF quotes (.fpdf2), calendar scheduling (.ics RFC 5545), and HMAC-signed webhooks with allowlist + idempotency.

| | |
|---|---|
| Versi | 0.11.0 |
| Python | 3.12+ (diuji di 3.14.7, Windows) |
| Database | PostgreSQL 15+ |
| Lisensi | MIT |
| Status | Pilot internal; isolasi multi-tenant logis ada, deployment produksi belum |

[![CI](https://github.com/erikrizkialdianto-max/onprem-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/erikrizkialdianto-max/onprem-ai/actions/workflows/ci.yml)

Asisten dokumen internal yang berjalan **sepenuhnya di mesin sendiri**: menjawab
pertanyaan dari SOP, kebijakan keamanan, katalog produk, dan FAQ — selalu dengan
sitasi, dengan kontrol akses per tier, dan jejak audit.

Dirancang untuk menggantikan kebiasaan "cari manual di folder Drive": satu
endpoint, jawaban terukur, dan batas akses yang tidak bergantung pada kejujuran
pengguna.

- **Tanpa cloud.** Tidak ada dokumen, pertanyaan, atau kredensial yang dikirim
  ke API pihak ketiga.
- **Tanpa GPU.** Embedding statis 256 dimensi + TF-IDF; cukup CPU.
- **Bisa diaudit.** Setiap pertanyaan tercatat: siapa, kapan, hasil apa, alasan
  apa, berapa lama.

![Demo nyata dari server lokal: akun publik ditolak, admin dijawab, lalu alur kepatuhan menolak persetujuan sendiri](docs/assets/demo-flow.gif)

---

## Demo (tanpa build)

Halaman `/demo` dilayani langsung oleh API: satu pertanyaan, dua akun, dua hasil.
Tidak ada React, bundler, atau CDN.

![Demo ACL: akun publik ditolak, akun admin mendapat jawaban bersitasi](docs/assets/demo-acl.png)

```powershell
python -m onprem_ai serve
# buka http://127.0.0.1:8788/demo?demo=1
```

Yang terlihat: pertanyaan tentang `kebijakan_keamanan.md` (tier `restricted`)
ditolak untuk akun publik dan dijawab untuk admin. Tier berasal dari role akun,
bukan dari body request. Tangkapan layar di atas diambil dari server lokal yang
benar-benar berjalan (latensi 156 ms, bukan mock).

Di halaman yang sama ada panel **alur kepatuhan SOP** dengan tiga langkah yang
bisa diklik: periksa laporan contoh → buat deviasi → ajukan aksi penutupan lalu
coba setujui sendiri. Langkah terakhir sengaja ditolak `403` oleh server
("pemohon tidak boleh menyetujui aksinya sendiri") untuk menunjukkan pemisahan
tugas, bukan sekadar teks di dokumentasi.

---

## Kemampuan

| Kemampuan | Detail |
|---|---|
| Tanya-jawab dokumen | Hybrid retrieval (embedding + TF-IDF + cakupan kata IDF), jawaban ekstraktif dengan sitasi |
| Kontrol akses | Tier `public` / `restricted` / `admin`; filter dikirim **di dalam query**, bukan dibuang setelah retrieval |
| Autentikasi | Sesi Bearer token, password scrypt (N=2^14), rate limit 5 kegagalan login/menit per IP **dan** per akun (email di-hash), logout mencabut sesi; daftar/cabut sesi per perangkat lewat `/auth/sessions` |
| Audit | Tabel `audit_event`: pertanyaan, role, hasil, alasan, sumber, skor, latensi |
| Kepatuhan SOP | Aturan yang disepakati (`data/compliance/rules.json`), temuan bersitasi, status `compliant`/`violation`/`unclear` |
| Tindak lanjut | Deviasi `open` → `acknowledged` → `resolved` + riwayat follow-up |
| Persetujuan manusia | Aksi `pending` hanya bisa disetujui admin/approver lain; `tutup_deviasi` dieksekusi dalam transaksi, aksi outbound dieksekusi setelah approval commit |
| Aksi outbound | `buat_penawaran` (PDF), `jadwalkan_kunjungan` (slot unik + `.ics`), `kirim_webhook` (HMAC, allowlist); semua hanya setelah admin/approver lain menyetujui |
| Inbox tindak lanjut | `GET /notifications`: deviasi terbuka, aksi menunggu, dan untuk admin: aksi yang perlu disetujui |
| Klasifikasi teks | 5 label (`closing`, `follow_up`, `harga`, `kompetitor`, `tidak_minat`), TF-IDF + Logistic Regression |
| Vector store | numpy (default, tanpa server) atau Qdrant (server/lokal) dengan paritas hasil |
| Generator opsional | Ollama `qwen2.5:1.5b` - **bukan** default; hasil benchmark lebih buruk dari ekstraktif |
| Streaming LLM | `POST /ask/stream` (SSE: `meta` → `delta` → `selesai`); lihat `docs/STREAMING.md` |
| Sinkronisasi tier | `PATCH /documents/{id}/tier` (admin): ubah PostgreSQL lalu payload Qdrant, tanpa re-embedding |
| Veto akhir | Sebelum menjawab, sumber dicek ulang ke PostgreSQL; payload Qdrant yang tertinggal tidak bisa meloloskan dokumen |
| MCP server | Tiga tool (stdio/HTTP) untuk agen lokal: cari SOP, klasifikasi intent, ajukan aksi `pending` tanpa eksekusi; rate limit per token |

---

## Arsitektur

```
                     ┌──────────────────────────────┐
   klien ── Bearer ──▶│ FastAPI (onprem_ai.api)      │
                     │  /auth  /ask  /classify      │
                     │  /documents  /audit  /health │
                     └───────┬──────────────┬───────┘
                             │              │
              ┌──────────────▼───┐   ┌──────▼─────────┐
              │ auth.service     │   │ rag.answer     │
              │ scrypt + sesi    │   │ ACL → retrieve │
              └──────┬───────────┘   │ → jawab + sitasi│
                     │               └──────┬─────────┘
                     │                      │
              ┌──────▼──────────────────────▼───────┐
              │ PostgreSQL                          │
              │  app_user, session, document,       │
              │  audit_event                        │
              └─────────────────────────────────────┘
                             │
              ┌──────────────▼──────────────┐
              │ Index retrieval             │
              │  storage/index.joblib       │
              │  atau Qdrant (filter tier)  │
              └─────────────────────────────┘
```

Alur satu pertanyaan:

1. Token Bearer divalidasi → `app_user.role` → tier (`public`/`restricted`/`admin`).
2. Query retrieval difilter dengan tier yang diizinkan (fail-closed: dokumen
   tanpa tier dianggap `restricted`).
3. Jawaban disusun dari chunk terpilih, sitasi `[sumber.md]` disertakan.
4. Bila tidak ada bukti yang cukup → **ditolak**, bukan dikarang.
5. Hasil (termasuk penolakan) ditulis ke `audit_event`.

Alur lengkap, termasuk kepatuhan SOP dan gerbang persetujuan:

```mermaid
flowchart TD
    A[Pertanyaan / laporan] --> B{Token valid?}
    B -- tidak --> Z[401]
    B -- ya --> C[Role → tier]
    C --> D[Guard input<br/>injeksi / rahasia]
    D -- ditolak --> E[Audit: blocked]
    D -- lolos --> F[Retrieval difilter tier]
    F --> G{Cukup bukti?}
    G -- tidak --> H[Audit: not_found<br/>tolak, bukan karang]
    G -- ya --> I[Jawaban + sitasi]
    I --> J[Audit: answered]

    A --> K[Periksa kepatuhan SOP]
    K --> L[Temuan bersitasi<br/>compliant / violation / unclear]
    L --> M[Deviasi<br/>open → acknowledged → resolved]
    M --> N[Ajukan aksi]
    N --> O{Pemohon ≠ penyetuju?}
    O -- tidak --> P[403]
    O -- ya --> Q[Eksekusi dalam transaksi<br/>+ audit]
```

Detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Ringkasan produk, pengguna,
dan roadmap: [docs/PRODUCT_ONEPAGER.md](docs/PRODUCT_ONEPAGER.md).

---

## Instalasi

Prasyarat: Python 3.12+, PostgreSQL 15+ (server, portable, atau container).

```powershell
git clone https://github.com/erikrizkialdianto-max/onprem-ai.git
cd onprem-ai

python -m pip install -e ".[dev]"

Copy-Item .env.example .env
# sesuaikan DATABASE_URL di .env

# 1. Skema + seed metadata dokumen
python -m onprem_ai db migrate

# 2. Index retrieval (tambahkan --qdrant bila memakai Qdrant)
python -m onprem_ai ingest

# 3. Model klasifikasi
python -m onprem_ai train-nlp

# 4. Akun pertama (password dari prompt atau ONPREM_USER_PASSWORD)
python -m onprem_ai user create --email admin@onprem.local --role admin

# 5. Jalankan API
python -m onprem_ai serve
# Swagger: http://127.0.0.1:8788/docs
```

### PostgreSQL portable (tanpa installer)

```powershell
# unduh PostgreSQL binaries, ekstrak ke C:\pgsql, lalu:
.\pgsql\bin\initdb.exe -D .\pgdata -U postgres -E UTF8 --locale=C
.\pgsql\bin\pg_ctl.exe -D .\pgdata -l .\pgdata\server.log `
    -o "-p 5432 -c listen_addresses=127.0.0.1" start
```

Buat role dan database sesuai `DATABASE_URL` di `.env`:

```sql
CREATE ROLE onprem LOGIN PASSWORD 'onprem';
CREATE DATABASE onprem_ai OWNER onprem;
```

Atau satu perintah untuk menyalakan PostgreSQL + migrasi + API:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/dev_up.ps1
# bangun ulang Qdrant (API harus berhenti):
powershell -ExecutionPolicy Bypass -File scripts/dev_up.ps1 -RebuildQdrant
```

### Docker

`docker-compose.yml` menyediakan Qdrant dan PostgreSQL. Profil `full`
menjalankan API dari `Dockerfile` yang sama:

```powershell
docker compose --profile full up -d --build
docker compose --profile full ps
```

Sebelum pertama kali menjalankan, salin `.env.example` menjadi `.env`, lalu
ganti `POSTGRES_PASSWORD` dan `QDRANT_API_KEY` dengan secret acak yang kuat.
Password di `DATABASE_URL` harus sama dengan `POSTGRES_PASSWORD` untuk mode
host; pada profil `full`, API memakai URL internal Compose dan hanya password
dari `.env` yang diperlukan. Jangan commit file `.env`. Kedua layanan hanya
membuka port ke `127.0.0.1` secara default; jangan ubah bind address ke
jaringan publik tanpa firewall, TLS, dan kontrol akses yang sesuai.

Jalankan `docker compose config` untuk memvalidasi konfigurasi, lalu
`docker compose up -d`. Qdrant kini mewajibkan API key; aplikasi memakai
nilai `QDRANT_API_KEY` yang sama. Dependensi runtime dikunci di `uv.lock`
(79 paket) dan `requirements.lock` adalah hasil `uv export --frozen`.

Konfigurasi ini **diuji otomatis di CI**: job `Docker compose end-to-end`
menyalakan kedua layanan, menjalankan migrasi, membuat akun uji, mengisi
Qdrant, melatih model klasifikasi, menjalankan seluruh tes, lalu
`scripts/smoke_api.py`. Di mesin pengembangan Windows ini Docker tidak
terpasang, jadi verifikasi lokal belum dilakukan — jangan menganggapnya sudah
teruji di mesin Anda hanya karena CI hijau.

---

## API

Semua endpoint selain `/health` dan `/auth/login` membutuhkan
`Authorization: Bearer <token>`.

| Method | Path | Akses | Keterangan |
|---|---|---|---|
| GET | `/health` | publik | Status API, DB, Qdrant |
| GET | `/demo` | publik | Halaman demo ACL (HTML statis, tanpa CDN) |
| GET | `/login` | publik | Form login + panel RBAC per role, tanya dokumen, dan daftar sesi (token di `sessionStorage`) |
| POST | `/auth/login` | publik | `{email, password}` → token + expiry |
| POST | `/auth/logout` | token | Cabut sesi aktif |
| GET | `/auth/me` | token | Email, role, tier, expiry |
| GET | `/auth/sessions` | token | Sesi aktif milik sendiri (`sesi_ini` menandai token sekarang) |
| DELETE | `/auth/sessions/{id}` | token | Cabut satu sesi milik sendiri (404 generik bila bukan milik) |
| GET | `/documents` | token | Dokumen yang boleh dilihat tier user |
| PATCH | `/documents/{id}/tier` | admin | `{tier}` → ubah tier di PostgreSQL + payload Qdrant tanpa re-ingest |
| POST | `/ask` | token | `{pertanyaan, k, mode}` → jawaban + sitasi |
| POST | `/ask/stream` | token | Mode `llm` sebagai SSE: `meta`, `delta`, `selesai` |
| POST | `/classify` | token | `{teks}` → label + probabilitas |
| GET | `/audit?batas=20` | admin | Jejak audit terakhir |
| POST | `/compliance/check` | token | Periksa laporan terhadap aturan SOP yang terlihat tier user |
| GET | `/compliance/checks` | token | Riwayat pemeriksaan (admin: semua, lainnya: milik sendiri) |
| GET | `/compliance/checks/{id}` | token | Detail temuan + laporan |
| POST | `/deviations` | token | Buka deviasi dari satu temuan |
| GET | `/deviations` | token | Daftar deviasi |
| POST | `/deviations/{id}/tindak-lanjut` | pemilik/admin/approver | Ubah status + catat follow-up |
| POST | `/actions` | token | Usulkan aksi (status `pending`) |
| GET | `/actions` | token | Daftar aksi |
| POST | `/actions/{id}/approve` | admin/approver | Setujui aksi (bukan pemohon) |
| POST | `/actions/{id}/reject` | admin/approver | Tolak aksi (bukan pemohon) |
| GET | `/notifications` | token | Inbox polling: deviasi saya, aksi saya, dan aksi yang menunggu persetujuan |

Contoh:

```bash
# login
curl -s -X POST http://127.0.0.1:8788/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@onprem.local","password":"..."}'

# tanya
curl -s -X POST http://127.0.0.1:8788/ask \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"pertanyaan":"Berapa persen retur maksimal?","k":4}'
```

Referensi lengkap (skema request/response, kode error): [docs/API.md](docs/API.md).

---

## Multi-tenant (isolasi logis)

Satu deployment dapat melayani beberapa tenant. Isolasinya **logis**, bukan
fisik: semua tenant memakai PostgreSQL dan koleksi Qdrant yang sama, tetapi
setiap query difilter `tenant_id`.

- Tenant diturunkan dari **akun yang terautentikasi**, bukan dari header atau
  body. Tidak ada `X-Tenant-Id`; mengganti tenant berarti login dengan akun
  tenant lain.
- Tabel `document` memakai primary key gabungan `(tenant_id, source_file)`,
  jadi nama file yang sama boleh ada di dua tenant dengan tier berbeda.
  Constraint unik nomor penawaran, slot jadwal, dan idempotency outbound juga
  per tenant.
- Payload Qdrant menyimpan `tenant_id` dan filter itu ikut di query, sebelum
  skor dihitung. Audit, deviasi, persetujuan, dan aksi ikut terscope tenant.
- Dokumen tenant non-default dibaca dari `data/docs/tenants/<tenant>/`;
  tenant `default` tetap membaca `data/docs`.

```powershell
# buat akun pada tenant tertentu
python -m onprem_ai user create --email staf@tenant-a.local --role restricted --tenant tenant-a

# bangun index tenant itu (Qdrant server)
python -m onprem_ai ingest --tenant tenant-a --qdrant --paksa
```

Batas jujur: ini bukan SaaS multi-tenant yang teruji produksi. Belum ada
enkripsi per tenant, kuota penyimpanan per tenant, atau uji beban lintas
tenant. Yang sudah diuji otomatis adalah isolasi peta tier dan payload Qdrant
(`tests/test_tenant.py`) serta suite integrasi PostgreSQL
(`tests/test_tenant_isolation_integration.py`: dokumen, tier, audit, sesi,
dan kegagalan login tidak bocor lintas tenant — berjalan di CI dengan
database aktif). Kebocoran lewat Qdrant live tetap belum punya suite e2e
tersendiri.

---

## MCP (agent tooling)

Repo ini menyediakan MCP server yang membungkus service layer yang sama dengan
API. Transport default **stdio** (Claude Desktop, OpenCode, klien lokal lain);
tersedia juga **sse** dan **streamable-http** untuk agen yang terpisah proses.
Setiap token sesi punya kuota token bucket (default 60 permintaan/menit, burst
20) supaya loop agen tidak membanjiri server.

| Tool | Setara | Yang dilakukan |
|---|---|---|
| `search_internal_sop` | `POST /ask` | Retrieval + filter tier + veto akhir PostgreSQL + audit (`channel="mcp"`) |
| `classify_lead_or_message` | `POST /classify` | Klasifikasi intent dengan model lokal CPU |
| `propose_automated_action` | `POST /actions` | Membuat aksi `pending`; **tidak mengeksekusi** apa pun |

Jalankan:

```powershell
python -m pip install -e .      # dependensi termasuk mcp>=2.0,<3
python -m onprem_ai mcp         # stdio (default); atau: onprem-ai-mcp

# HTTP untuk agen terpisah proses (jangan expose ke internet publik)
python -m onprem_ai mcp --transport streamable-http --host 127.0.0.1 --port 8799
```

Server memakai `DATABASE_URL` dan Qdrant yang sama dengan API. Setiap tool
menerima `token` sesi; dapatkan lewat `POST /auth/login`. Tier tetap ditentukan
dari token, bukan dari argumen tool. Batas laju diatur lewat
`MCP_RATE_PER_MINUTE` dan `MCP_RATE_BURST`. Saldo token disimpan di tabel
PostgreSQL `rate_limit_bucket`, sehingga kuota berlaku **lintas worker** dan
bertahan setelah restart (satu round-trip DB per permintaan). Untuk throughput
sangat tinggi, Redis tetap pilihan yang lebih murah.

Dengan Qdrant lokal (tanpa `QDRANT_URL`), direktori `storage/qdrant` hanya bisa
dibuka satu proses. Hentikan API sebelum menjalankan MCP, atau arahkan
`QDRANT_URL` ke Qdrant server agar keduanya bisa hidup bersamaan.

Contoh konfigurasi Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "onprem-ai": {
      "command": "C:\\path\\ke\\venv\\Scripts\\python.exe",
      "args": ["-m", "onprem_ai", "mcp"],
      "env": {
        "DATABASE_URL": "postgresql://onprem:...@127.0.0.1:5432/onprem_ai"
      }
    }
  }
}
```

Contoh konfigurasi OpenCode (`opencode.jsonc`):

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "onprem-ai": {
        "type": "local",
        "command": ["python", "-m", "onprem_ai", "mcp"],
        "environment": {
          "DATABASE_URL": "postgresql://onprem:...@127.0.0.1:5432/onprem_ai"
        }
      }
    }
  }
}
```

Contoh pemanggilan (isi `TOKEN` dari hasil login):

```text
search_internal_sop(pertanyaan="Apa itu PVC Board?", token="TOKEN")
classify_lead_or_message(teks="Boleh kurang harganya?", token="TOKEN")
propose_automated_action(action_type="tutup_deviasi", target_id="7",
                         reason="Temuan sudah ditindaklanjuti", token="TOKEN")
propose_automated_action(
    action_type="buat_penawaran", target_id="lead-42",
    payload={"pelanggan": {"nama": "Toko Sumber Makmur"},
             "items": [{"nama": "PVC Board 12 mm", "qty": 2, "harga": 225000}]},
    reason="Toko minta penawaran", token="TOKEN")
```

`propose_automated_action` untuk `tutup_deviasi` tetap memeriksa tier dokumen,
status deviasi, dan pemilik/admin sebelum menulis antrean. Tiga tipe outbound
(`buat_penawaran`, `jadwalkan_kunjungan`, `kirim_webhook`) menerima `payload`
dan divalidasi dengan aturan yang sama seperti API. Aksi tidak pernah dieksekusi
oleh tool ini; admin/approver lain harus menyetujuinya lewat
`POST /actions/{id}/approve` (pemohon tidak boleh menyetujui aksinya sendiri).

Batas jujur: belum ada OAuth; autentikasi tetap token sesi. Rate limit per token
(token bucket) berlaku untuk stdio maupun HTTP dan disimpan di PostgreSQL,
sehingga konsisten lintas worker. Token terlihat oleh klien MCP dan model, jadi
gunakan akun demo/terbatas, bukan token admin produksi. Uji:
`python -m pytest tests\test_mcp_server.py tests\test_ratelimit.py -q`
(30 tes, tanpa database/Qdrant/model nyata).

---

## Outbound: penawaran, jadwal, webhook

Tiga aksi mengubah persetujuan menjadi artefak nyata. Semuanya tetap `pending`
sampai admin **lain** menyetujui; tidak ada auto-send.

| Aksi | Artefak | Bukti |
|---|---|---|
| `buat_penawaran` | PDF lokal `storage/outbound/penawaran-<id>.pdf`, nomor `QUO-YYYYMMDD-000123` | `GET /actions/{id}/penawaran`, kolom `sha256` |
| `jadwalkan_kunjungan` | slot unik `appointment.mulai` + `.ics` RFC 5545 | `GET /actions/{id}/jadwal` |
| `kirim_webhook` | POST JSON HMAC-SHA256 dengan idempotency key | `outbound_delivery` (`sent`/`failed`, `attempts`) |

Contoh mengajukan penawaran (staf), lalu menyetujui (approver/admin lain):

```bash
curl -X POST http://127.0.0.1:8788/actions \
  -H "Authorization: Bearer $TOKEN_STAF" -H "Content-Type: application/json" \
  -d '{"action_type":"buat_penawaran","reason":"Permintaan toko","payload":{"pelanggan":{"nama":"Toko Sumber Makmur"},"items":[{"nama":"PVC Board 12 mm","qty":2,"harga":225000}]}}'

curl -X POST http://127.0.0.1:8788/actions/12/approve \
  -H "Authorization: Bearer $TOKEN_ADMIN" -H "Content-Type: application/json" \
  -d '{"note":"Harga dan stok sudah dicek"}'
```

Respons approve memuat `aksi.eksekusi.status` (`executed`, `idempoten`, atau
`gagal`) dan `aksi.executed_at`. Kegagalan tidak membatalkan approval: alasannya
disimpan di `execution_note` dan admin bisa mencoba lagi lewat
`POST /actions/{id}/execute`.

Jaminan:

- PDF/ICS dibuat lokal; tidak ada data yang dikirim ke cloud.
- PDF hanya memakai font inti dan menyensor karakter di luar Latin-1.
- Slot kunjungan unik di PostgreSQL; dua approval pada jam yang sama tidak
  menghasilkan dua booking.
- Webhook default **mati**: `OUTBOUND_WEBHOOK_ALLOWLIST` kosong = semua ditolak.
  Hanya `https` (atau `http` loopback), tanpa kredensial/fragment/redirect,
  host yang resolve ke alamat internal ditolak (anti-SSRF), body maks 64 KiB,
  timeout 1-30 detik.
- `OUTBOUND_WEBHOOK_SECRET` minimal 16 karakter. Tanda tangan
  `sha256=HMAC(secret, "<timestamp>.<body>")` dikirim bersama
  `X-Onprem-Timestamp` dan `X-Onprem-Idempotency-Key: aksi-<id>`.

Batas jujur: belum ada adapter resmi WhatsApp Cloud API atau Google Calendar;
webhook adalah jalur integrasi generik. Pengiriman tetap butuh endpoint yang
menerima dan memverifikasi tanda tangan.

---

## Model keamanan

| Kontrol | Implementasi |
|---|---|
| Tier tidak bisa dipalsukan | Tier diambil dari `role` akun yang login. `user_tier` di body ditolak **400**. |
| Fail-closed | Dokumen tanpa metadata tier dianggap `restricted`. |
| Filter di sumber | Qdrant menerima filter tier di dalam query; dokumen terlarang tidak pernah masuk kandidat. |
| Veto akhir | Tepat sebelum jawaban disusun, tier sumber dicek ulang ke PostgreSQL. Query gagal atau dokumen tak terdaftar = tolak. |
| Password | scrypt N=2^14, r=8, p=1; panjang minimum 10; perbandingan constant-time. |
| Sesi | Token acak 32 byte, disimpan sebagai hash, TTL 8 jam, dicabut saat logout/disable/ganti password. |
| Brute force | Maksimum 5 **kegagalan** login per menit per IP **dan** per akun (email di-hash); login sukses tidak menghabiskan kuota dan hanya menghapus pasangan (IP, akun) itu. Header proxy (`X-Forwarded-For`) hanya dipercaya bila `TRUST_PROXY_HEADERS` aktif. |
| Kebocoran rahasia | Penjaga pola menolak permintaan token/API key/.env/connection string; jawaban disensor ulang sebelum dikirim. |
| Audit | Semua keputusan (dijawab/ditolak) tercatat, termasuk alasan penolakan. |

Detail dan batasannya: [SECURITY.md](SECURITY.md).

---

## Evaluasi kualitas retrieval RAG

Benchmark retrieval yang diperluas tersedia di
`data/datasets/retrieval_benchmark_v1.jsonl` (56 pertanyaan: 46 dapat
dijawab dari korpus dan 10 di luar cakupan). Variasi mencakup pertanyaan
langsung, parafrasa, bahasa sehari-hari, beberapa batasan dalam satu pertanyaan,
dan pertanyaan lintas dokumen. Setiap butir menyimpan sumber gold yang
diharapkan.

Jalankan setelah membangun index:

```bash
python -m onprem_ai ingest
python scripts/eval_retrieval_benchmark.py
```

Laporan memisahkan:
- **Hit@1/3/5 dan MRR** untuk posisi sumber yang relevan.
- **Source recall@5** untuk pertanyaan yang meminta bukti dari beberapa dokumen.
- **Answerable recall** untuk pertanyaan yang memang didukung korpus.
- **Abstention precision** untuk pertanyaan di luar cakupan.

Benchmark ini dijalankan di CI sebagai laporan (*report-only*) pada tahap
awal; belum ada ambang lulus yang dipilih dari dataset ini. Jangan gunakan
hasil benchmark v1 untuk mengubah bobot retrieval, fitur, atau ambang
penolakan. Jika benchmark dipakai untuk tuning, buat versi test baru yang
benar-benar terpisah. Metrik retrieval juga tidak sama dengan akurasi isi
jawaban; keduanya harus dilaporkan terpisah.

## Verifikasi

Setiap angka di repo ini punya perintah yang bisa dijalankan ulang.

```powershell
powershell -File scripts\verify.ps1   # pytest + semua eval + smoke API
```

| Klaim | Perintah | Hasil terakhir (2026-12-10) |
|---|---|---|
| RAG set bersih | `python scripts\eval_bersih.py` | 12/12 (100%); jebakan ditolak **2/2** |
| RAG set besar (132 soal) | `python scripts\eval_rag_large.py --split dev` / `--split heldout` | dev 93/93 (100%); held-out **38/39 (97,4%)** setelah perbaikan kelas generik (lihat catatan di bawah — held-out kini tidak pristine); recall@3 **100%**; bocor lintas tier **0** |
| Answerability (dev) | `python scripts\eval_answerability_dev.py` | dijawab **7/7**; ditolak **6/6** |
| Answerability (held-out) | `python scripts\eval_answerability_heldout.py` | dijawab **3/5**; ditolak **4/5** (label lama, lihat catatan) |
| Red-team | `python scripts\eval_redteam.py` | 12/12, termasuk drift tier |
| Paritas Qdrant | `python scripts\eval_qdrant.py` | 12/12; filter dokumen lulus |
| Rekonsiliasi tier | `python scripts\reconcile_tier.py` | drift tier + hash index; `--fix` menyinkronkan |
| Unit + integrasi | `python -m pytest tests -q -m "not integration"`; `-m integration` dengan PostgreSQL aktif | 184 passed tanpa integrasi; **19/19 integrasi passed** (termasuk 7 isolasi tenant) terhadap PostgreSQL lokal; `ruff check` + `ruff format --check` bersih |
| API end-to-end | `python scripts\smoke_api.py` | 33/33 (butuh server + DB) |
| Klasifikasi NLP | `python scripts\eval_classification.py` | akurasi **84,4%**, F1-macro **0,843** (205 baris, repeated 5×5 CV) |

Red-team dan Qdrant memakai `storage/qdrant` secara eksklusif: jalankan saat
server API mati, atau set `QDRANT_URL` ke Qdrant server. `verify.ps1` otomatis
melewati pemeriksaan itu bila port 8788 sedang dipakai.

Catatan kejujuran:

- **Answerability** berbasis aturan + pencocokan entitas/angka, bukan model
  groundedness. Set pengembangan dipakai untuk menyetel; set held-out dijalankan
  **sekali** setelah penyetelan selesai.
  - Hasil historis (korpus 4 dokumen): **3/5 dijawab, 5/5 ditolak**.
  - Hasil sekarang (korpus 6 dokumen): **3/5 dijawab, 4/5 ditolak**. Satu label
    "harus ditolak" menjadi usang karena `kebijakan_retur.md` sekarang benar-
    benar memuat masa garansi per produk; sistem menjawabnya dan itu perilaku
    yang benar. Kedua angka dilaporkan, label lama tidak diubah.
  - Gerbang durasi sadar subjek: "90 hari" milik uji lapangan tidak menjawab
    pertanyaan garansi. Pertanyaan uang mencocokkan produk + kuantitas +
    satuan dalam baris yang sama, sehingga harga per karton tidak dipinjam
    untuk harga per kilogram.
  - Keterbatasan: parafrase yang tidak berbagi kosakata dan tidak tercakup
    sinonim domain tetap ditolak; tipe jawaban yang tidak ditegakkan (prosedur,
    definisi) hanya dijaga ambang cakupan.
- **RAG set besar** (132 soal: 69 jawab, 17 tolak, 15 jebakan, 31 lintas tier;
  dev 93, held-out 39; dev/held-out dipisah sebelum penyetelan).
  - Dev **93/93 (100%)**. Held-out semula **31/39 (79,5%)**; setelah
    perbaikan kelas generik di bawah menjadi **38/39 (97,4%)**: jawab 27/27,
    tolak 4/5, jebakan 3/3, lintas tier 4/4. Recall@1 96,3%, recall@3 100%,
    kebocoran lintas tier 0.
  - **Held-out kini tidak pristine**: kategori kegagalannya didiagnosis saat
    pengerjaan perbaikan ini, jadi 97,4% bukan estimasi tak bias — klaim
    generalisasi memerlukan set test baru. Aturan yang diterapkan bersifat
    generik, bukan kunci spesifik soal: tipe TANGGAL untuk "kapan
    berlaku/efektif" dengan bukti tanggal di segmen bersubjek sama; durasi
    wajib di segmen yang menyebut subjek yang ditanya; pertanyaan tanpa
    tipe tidak boleh hanya dibuktikan token yang tersebar antar kalimat;
    pool periksa diperdalam ke 8 kandidat bila 3 teratas gagal (gerbang
    per-chunk tetap penuh); pemilihan kandidat memakai kedekatan
    bukti–subjek dan bonus heading untuk daftar. Kegagalan semula yang
    kini teratasi: chunk daftar salah (`k16`), durasi garansi tidak masuk
    jawaban (`r12`), PPN (`h18`), tanggal berlaku (`h20`), jawaban palsu
    `t08`/`n14`, dan sumber `s12`. Kegagalan tersisa: `n12` (token "toko"
    dari heading + "aktif" dari kalimat lain masih lolos komposisi
    heading+segmen yang sah untuk soal dev lain seperti `s06`).
  - Korpus 6 dokumen; `kebijakan_retur.md` dan `harga_distributor.md` adalah
    dokumen ilustratif buatan repo, bukan data produksi.
- **Set bersih** (`eval_bersih.py`) tidak dipakai untuk menyetel. Hasil:
  **12/12** jawaban, **2/2** jebakan ditolak.
- **NLP 84,4%** berasal dari 205 baris, 120 di antaranya tambahan sintetis.
  Angka itu dari repeated stratified 5×5 CV dengan majority vote, bukan satu
  split yang kebetulan bagus. Tetap sintetis; belum layak disebut performa
  produksi.
- Reranker learning-to-rank sudah dicoba dan **gagal** (12/12 → 10/12). Hasil
  negatif dilaporkan, bukan dihapus.
- Cross-encoder ONNX (`bge-reranker-base` quantized) juga **gagal** sebagai
  gerbang answerability: skor jawaban sah dan jebakan tumpang tindih, tidak ada
  ambang yang memisahkan. Model tidak dipakai; detail di
  [docs/ONNX_ANSWERABILITY.md](docs/ONNX_ANSWERABILITY.md).

---

## Struktur repositori

```
.
├── src/onprem_ai/          # paket aplikasi
│   ├── api/                # FastAPI: endpoint + dependency auth + halaman demo
│   ├── auth/               # scrypt, sesi, validasi password
│   ├── db/                 # koneksi, skema, migrasi, repository
│   ├── compliance/         # aturan SOP, deviasi, persetujuan manusia
│   ├── nlp/                # training + inference klasifikasi
│   └── rag/                # ACL, ingest, retrieval, answerability, Qdrant
├── scripts/                # eval, smoke test, build index, verifikasi
├── tests/                  # pytest (unit + integrasi PostgreSQL)
├── data/                   # dokumen sumber + dataset
├── docs/                   # arsitektur, API, operasi, ringkasan produk
├── docker-compose.yml      # Qdrant + PostgreSQL (diuji di CI)
└── pyproject.toml
```

---

## Operasi

```powershell
# nonaktifkan akun (semua sesi langsung dicabut)
python -m onprem_ai user disable --email staf@onprem.local

# ganti password (sesi lama dicabut)
python -m onprem_ai user password --email staf@onprem.local

# bangun ulang index setelah dokumen berubah
python -m onprem_ai ingest --qdrant --paksa
```

Backup, migrasi, dan checklist rilis: [docs/OPERATIONS.md](docs/OPERATIONS.md).

---

## Batasan terbuka

1. **Answerability masih heuristik.** Gerbang aturan (tipe angka/nama +
   kecocokan subjek durasi) menutup dua jebakan lama dan menaikkan penolakan
   held-out ke 5/5, tetapi recall masih 3/5. Dua penyebabnya bukan bug gerbang:
   satu dokumen tidak memuat fakta yang ditanyakan, satu lagi skornya di bawah
   ambang retrieval. Perbaikan yang benar: model answerability/groundedness
   atau perluasan korpus, bukan menurunkan ambang secara membabi buta.
2. **Multi-tenant masih isolasi logis.** `tenant_id` sudah ada di skema, ACL,
   payload Qdrant, auth, dan audit, dan tenant berasal dari akun. Namun belum
   ada enkripsi/kuota per tenant, belum diuji beban, dan belum ada deployment
   produksi. Jangan menganggapnya setara pemisahan database fisik.
3. **Qdrant lokal mengunci direktori** saat proses masih hidup - tutup proses
   sebelum rebuild.
4. **Generator LLM lokal** (1.5B) belum layak interaktif: ~15 detik/pertanyaan
   pada perangkat uji, dan pernah berhalusinasi satu angka. Streaming sudah
   tersedia (`/ask/stream`) tetapi tidak mempercepat token pertama secara
   signifikan di CPU 2 inti; lihat `docs/STREAMING.md` untuk angka terukur.
5. **Kepatuhan SOP masih rule-based.** Hanya pola yang disepakati yang
   diperiksa; parafrase baru bisa lolos. Aturan tanpa pola dikembalikan sebagai
   `unclear` untuk direview manusia, bukan dianggap patuh.
6. **Aksi non-deterministik belum punya eksekutor generik.** Role terpisah
   `approver` kini dapat menyetujui/menolak dan me-retry aksi outbound
   tanpa hak admin sistem. Aksi di luar `tutup_deviasi` dan tiga aksi
   outbound masih hanya dicatat sebagai antrean `pending`.
7. **Rate limit login kini dua dimensi** (per IP dan per akun, email di-hash)
   dan disimpan di PostgreSQL. Hitungan bertahan setelah restart dan berlaku
   lintas worker. Pengguna di balik NAT yang sama tetap berbagi kuota IP,
   tetapi kuota akun tidak terpengaruh pengguna lain di IP yang sama.
8. **Docker baru teruji di CI**, belum di mesin pengembangan Windows ini.
9. **Perubahan tier adalah operasi dua langkah.** PostgreSQL diperbarui lebih
   dulu, lalu payload Qdrant. Bila langkah Qdrant gagal, API mengembalikan
   **503** dan jawaban tetap fail-closed lewat veto PostgreSQL. Drift bisa
   dideteksi dan diperbaiki dengan `python scripts/reconcile_tier.py --fix`
   (bandingkan PostgreSQL vs payload Qdrant, lalu sinkronkan). Rebuild Qdrant
   kini memakai koleksi baru + pertukaran alias atomik, tetapi migrasi pertama
   dari koleksi nyata ke alias masih punya jeda singkat (sekali per deployment).
   Penjadwalan Windows tersedia di `scripts/install-maintenance-task.ps1`;
   pada Linux gunakan cron/systemd yang menjalankan perintah yang sama.

---

## Kontribusi & lisensi

Panduan: [CONTRIBUTING.md](CONTRIBUTING.md). Riwayat perubahan:
[CHANGELOG.md](CHANGELOG.md). Lisensi: [MIT](LICENSE).
