# On-Prem AI

Asisten dokumen internal yang berjalan **sepenuhnya di mesin sendiri**: menjawab
pertanyaan dari SOP, kebijakan keamanan, katalog produk, dan FAQ — selalu dengan
sitasi, dengan kontrol akses per tier, dan jejak audit.

Dipakai untuk menggantikan kebiasaan "cari manual di folder Drive": satu
endpoint, jawaban terukur, dan batas akses yang tidak bergantung pada kejujuran
pengguna.

- **Tanpa cloud.** Tidak ada dokumen, pertanyaan, atau kredensial yang dikirim
  ke API pihak ketiga.
- **Tanpa GPU.** Embedding statis 256 dimensi + TF-IDF; cukup CPU.
- **Bisa diaudit.** Setiap pertanyaan tercatat: siapa, kapan, hasil apa, alasan
  apa, berapa lama.

| | |
|---|---|
| Versi | 0.6.1 |
| Python | 3.12+ (diuji di 3.14.7, Windows) |
| Database | PostgreSQL 15+ |
| Lisensi | MIT |
| Status | Dipakai internal; belum ada deployment produksi multi-tenant |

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

---

## Kemampuan

| Kemampuan | Detail |
|---|---|
| Tanya-jawab dokumen | Hybrid retrieval (embedding + TF-IDF + cakupan kata IDF), jawaban ekstraktif dengan sitasi |
| Kontrol akses | Tier `public` / `restricted` / `admin`; filter dikirim **di dalam query**, bukan dibuang setelah retrieval |
| Autentikasi | Sesi Bearer token, password scrypt (N=2^14), rate limit 5 kegagalan login/menit/IP, logout mencabut sesi |
| Audit | Tabel `audit_event`: pertanyaan, role, hasil, alasan, sumber, skor, latensi |
| Kepatuhan SOP | Aturan yang disepakati (`data/compliance/rules.json`), temuan bersitasi, status `compliant`/`violation`/`unclear` |
| Tindak lanjut | Deviasi `open` → `acknowledged` → `resolved` + riwayat follow-up |
| Persetujuan manusia | Aksi `pending` hanya bisa disetujui admin lain; aksi deterministik dieksekusi dalam transaksi yang sama |
| Inbox tindak lanjut | `GET /notifications`: deviasi terbuka, aksi menunggu, dan untuk admin: aksi yang perlu disetujui |
| Klasifikasi teks | 5 label (`closing`, `follow_up`, `harga`, `kompetitor`, `tidak_minat`), TF-IDF + Logistic Regression |
| Vector store | numpy (default, tanpa server) atau Qdrant (server/lokal) dengan paritas hasil |
| Generator opsional | Ollama `qwen2.5:1.5b` — **bukan** default; hasil benchmark lebih buruk dari ekstraktif |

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

Detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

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
python -m onprem_ai user create --email admin@local --role admin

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

`docker-compose.yml` menyediakan Qdrant dan PostgreSQL. **Belum diuji di mesin
pengembangan ini** karena Docker tidak terpasang; file hanya divalidasi sebagai
YAML. Gunakan hanya setelah menjalankan `docker compose config` dan uji asap.

---

## API

Semua endpoint selain `/health` dan `/auth/login` membutuhkan
`Authorization: Bearer <token>`.

| Method | Path | Akses | Keterangan |
|---|---|---|---|
| GET | `/health` | publik | Status API, DB, Qdrant |
| GET | `/demo` | publik | Halaman demo ACL (HTML statis, tanpa CDN) |
| POST | `/auth/login` | publik | `{email, password}` → token + expiry |
| POST | `/auth/logout` | token | Cabut sesi aktif |
| GET | `/auth/me` | token | Email, role, tier, expiry |
| GET | `/documents` | token | Dokumen yang boleh dilihat tier user |
| POST | `/ask` | token | `{pertanyaan, k, mode}` → jawaban + sitasi |
| POST | `/classify` | token | `{teks}` → label + probabilitas |
| GET | `/audit?batas=20` | admin | Jejak audit terakhir |
| POST | `/compliance/check` | token | Periksa laporan terhadap aturan SOP yang terlihat tier user |
| GET | `/compliance/checks` | token | Riwayat pemeriksaan (admin: semua, lainnya: milik sendiri) |
| GET | `/compliance/checks/{id}` | token | Detail temuan + laporan |
| POST | `/deviations` | token | Buka deviasi dari satu temuan |
| GET | `/deviations` | token | Daftar deviasi |
| POST | `/deviations/{id}/tindak-lanjut` | pemilik/admin | Ubah status + catat follow-up |
| POST | `/actions` | token | Usulkan aksi (status `pending`) |
| GET | `/actions` | token | Daftar aksi |
| POST | `/actions/{id}/approve` | admin | Setujui aksi (bukan pemohon) |
| POST | `/actions/{id}/reject` | admin | Tolak aksi |
| GET | `/notifications` | token | Inbox polling: deviasi saya, aksi saya, dan aksi yang menunggu persetujuan |

Contoh:

```bash
# login
curl -s -X POST http://127.0.0.1:8788/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@local","password":"..."}'

# tanya
curl -s -X POST http://127.0.0.1:8788/ask \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"pertanyaan":"Berapa persen retur maksimal?","k":4}'
```

Referensi lengkap (skema request/response, kode error): [docs/API.md](docs/API.md).

---

## Model keamanan

| Kontrol | Implementasi |
|---|---|
| Tier tidak bisa dipalsukan | Tier diambil dari `role` akun yang login. `user_tier` di body ditolak **400**. |
| Fail-closed | Dokumen tanpa metadata tier dianggap `restricted`. |
| Filter di sumber | Qdrant menerima filter tier di dalam query; dokumen terlarang tidak pernah masuk kandidat. |
| Password | scrypt N=2^14, r=8, p=1; panjang minimum 10; perbandingan constant-time. |
| Sesi | Token acak 32 byte, disimpan sebagai hash, TTL 8 jam, dicabut saat logout/disable/ganti password. |
| Brute force | Maksimum 5 **kegagalan** login per menit per IP; login sukses tidak menghabiskan kuota. |
| Kebocoran rahasia | Penjaga pola menolak permintaan token/API key/.env/connection string; jawaban disensor ulang sebelum dikirim. |
| Audit | Semua keputusan (dijawab/ditolak) tercatat, termasuk alasan penolakan. |

Detail dan batasannya: [SECURITY.md](SECURITY.md).

---

## Verifikasi

Setiap angka di repo ini punya perintah yang bisa dijalankan ulang.

```powershell
powershell -File scripts\verify.ps1   # pytest + semua eval + smoke API
```

| Klaim | Perintah | Hasil terakhir (2026-12-07) |
|---|---|---|
| RAG set bersih | `python scripts\eval_bersih.py` | 11/12 (91,7%); jebakan ditolak **2/2** |
| Answerability (dev) | `python scripts\eval_answerability_dev.py` | dijawab **7/7**; ditolak **6/6** |
| Answerability (held-out) | `python scripts\eval_answerability_heldout.py` | dijawab **3/5**; ditolak **4/5** |
| Red-team | `python scripts\eval_redteam.py` | 11/11 |
| Paritas Qdrant | `python scripts\eval_qdrant.py` | 12/12; filter dokumen lulus |
| Unit + integrasi | `python -m pytest tests -q` | 63 passed, 6 di-skip tanpa DB |
| API end-to-end | `python scripts\smoke_api.py` | 18/18 (butuh server + DB) |
| Klasifikasi NLP | `python -m onprem_ai train-nlp` | akurasi 72,7% pada data sintetis |

Red-team dan Qdrant memakai `storage/qdrant` secara eksklusif: jalankan saat
server API mati, atau set `QDRANT_URL` ke Qdrant server. `verify.ps1` otomatis
melewati pemeriksaan itu bila port 8788 sedang dipakai.

Catatan kejujuran:

- **Answerability** berbasis aturan, bukan model. Set pengembangan (7/7, 6/6)
  dipakai untuk menyetel; set held-out ditulis setelah gerbang dibekukan dan
  dijalankan **sekali**: **3/5 dijawab, 4/5 ditolak**. Yang gagal:
  - "Berapa harga distributor kawat bendrat?" — chunk terpilih tidak memuat
    baris harga, jadi gerbang uang menolak.
  - "Siapa yang menyetujui pengiriman email?" — retrieval tidak menemukan chunk
    yang relevan.
  - "Berapa lama garansi produk?" **lolos** karena ada angka durasi lain di
    konteks. Gerbang memeriksa tipe angka, bukan kecocokan angka dengan
    pertanyaan.
- **Set bersih** (`eval_bersih.py`) tidak dipakai untuk menyetel. Dua jebakannya
  kini ditolak setelah gerbang answerability ditambahkan; akurasi jawaban tetap
  11/12 karena satu pertanyaan memang tidak terjawab oleh retrieval.
- **NLP 72,7%** berasal dari 85 baris, 75 di antaranya sintetis. Belum layak
  disebut performa produksi.
- Reranker learning-to-rank sudah dicoba dan **gagal** (12/12 → 10/12). Hasil
  negatif dilaporkan, bukan dihapus.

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
├── docs/                   # arsitektur, API, operasi, catatan proyek
├── docker-compose.yml      # Qdrant + PostgreSQL (belum diuji lokal)
└── pyproject.toml
```

---

## Operasi

```powershell
# nonaktifkan akun (semua sesi langsung dicabut)
python -m onprem_ai user disable --email staf@local

# ganti password (sesi lama dicabut)
python -m onprem_ai user password --email staf@local

# bangun ulang index setelah dokumen berubah
python -m onprem_ai ingest --qdrant --paksa
```

Backup, migrasi, dan checklist rilis: [docs/OPERATIONS.md](docs/OPERATIONS.md).

---

## Batasan terbuka

1. **Answerability masih heuristik.** Gerbang aturan (tipe angka/nama) menutup
   dua jebakan lama, tetapi set held-out menunjukkan batasnya: 3/5 dijawab,
   4/5 ditolak, dan satu pertanyaan durasi masih lolos karena angka durasi lain
   muncul di konteks. Perbaikan yang benar: model answerability/groundedness.
2. **Belum ada multi-tenant.** Satu deployment = satu organisasi.
3. **Rate limit login disimpan di memori proses**; restart menghapus hitungan
   dan tidak berlaku lintas worker.
4. **Qdrant lokal mengunci direktori** saat proses masih hidup — tutup proses
   sebelum rebuild.
5. **Docker belum teruji** di lingkungan ini.
6. **Generator LLM lokal** (1.5B) belum layak interaktif: ~15 detik/pertanyaan
   dan pernah berhalusinasi satu angka.
7. **Kepatuhan SOP masih rule-based.** Hanya pola yang disepakati yang
   diperiksa; parafrase baru bisa lolos. Aturan tanpa pola dikembalikan sebagai
   `unclear` untuk direview manusia, bukan dianggap patuh.
8. **Approval baru untuk role `admin`.** Belum ada role approver terpisah, dan
   aksi di luar `tutup_deviasi` hanya dicatat untuk dieksekusi worker lain.

---

## Kontribusi & lisensi

Panduan: [CONTRIBUTING.md](CONTRIBUTING.md). Riwayat perubahan:
[CHANGELOG.md](CHANGELOG.md). Lisensi: [MIT](LICENSE).
