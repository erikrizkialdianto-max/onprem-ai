# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id/1.1.0/) dan
[Semantic Versioning](https://semver.org/lang/id/).

## [0.10.0] - 2026-12-10

### Ditambahkan

- Tiga aksi outbound yang baru dieksekusi **setelah** admin lain menyetujui:
  - `buat_penawaran`: PDF penawaran lokal (`fpdf2`, font inti) dengan nomor
    `QUO-YYYYMMDD-<id>`, rincian item, subtotal, diskon, total, dan SHA-256.
  - `jadwalkan_kunjungan`: slot unik di PostgreSQL + berkas kalender `.ics`
    RFC 5545 (escaping dan line folding).
  - `kirim_webhook`: POST JSON bertanda tangan HMAC-SHA256, idempotency key
    per aksi, allowlist origin, penolakan redirect, dan anti-SSRF.
- Tabel `quotation`, `appointment`, dan `outbound_delivery`. Satu aksi = satu
  artefak (`UNIQUE action_id`), sehingga retry tidak menggandakan hasil.
- Executor di `outbound/executor.py` berjalan di luar transaksi approval: file
  dan jaringan tidak mengunci baris `action_request`. Kegagalan dicatat di
  `execution_note`, approval tetap sah.
- Validasi payload saat `POST /actions` untuk tiga tipe outbound (gagal = 400,
  tidak masuk antrean).
- Endpoint `GET /actions/{id}`, `POST /actions/{id}/execute` (retry admin),
  `GET /actions/{id}/penawaran`, dan `GET /actions/{id}/jadwal`.
- Konfigurasi `OUTBOUND_DIR`, `OUTBOUND_WEBHOOK_ALLOWLIST`,
  `OUTBOUND_WEBHOOK_SECRET`, `OUTBOUND_TIMEOUT_SECONDS`, `COMPANY_NAME`,
  `COMPANY_ADDRESS`, `COMPANY_PHONE` di `.env.example`.
- `tests/test_outbound.py` (19 tes unit, termasuk server HTTP loopback nyata)
  dan `tests/test_outbound_integration.py` (3 tes PostgreSQL: PDF idempoten,
  slot bentrok, webhook tersimpan `sent`).
- Smoke API menambah 6 pemeriksaan: ajukan -> setujui -> eksekusi -> unduh PDF,
  detail artefak, akses publik ditolak, dan payload kosong ditolak.

### Keamanan

- Webhook default mati: allowlist kosong berarti semua URL ditolak.
- Hanya `https` (atau `http` untuk loopback), tanpa kredensial/fragment,
  redirect ditolak, host yang resolve ke alamat privat/loopback ditolak,
  body maksimum 64 KiB, timeout 1-30 detik.
- Secret minimal 16 karakter. Tanda tangan mengikat timestamp dan body.
- PDF/ICS dibuat lokal; tidak ada data yang dikirim ke pihak ketiga.

### Batas yang dicatat

- Belum ada adapter resmi WhatsApp Cloud API atau Google Calendar; webhook
  adalah jalur generik yang harus diverifikasi penerimanya.
- Belum ada penjadwalan ulang otomatis atau kalender dua arah.
- Tipe aksi lain tetap hanya dicatat `pending`; belum ada eksekutor generik.

### Hasil terukur (lokal, 2026-12-10)

- `python -m pytest tests -q`: **122 lulus** (110 unit + 12 integrasi).
- `python scripts/smoke_api.py`: **31/31** terhadap API nyata + PostgreSQL.
- Total baru: 19 tes unit outbound dan 3 tes integrasi outbound.

## [0.9.0] - 2026-12-10

### Ditambahkan

- MCP server stdio (`python -m onprem_ai mcp` atau `onprem-ai-mcp`) dengan tiga
  tool: `search_internal_sop`, `classify_lead_or_message`, dan
  `propose_automated_action`.
- Tool MCP memanggil service layer yang sama dengan API, bukan HTTP loopback:
  token diverifikasi ke tabel `session`, tier berasal dari token, dan pencarian
  tetap melewati filter tier + veto akhir PostgreSQL.
- `propose_automated_action` hanya membuat `action_request` berstatus
  `pending`. Tidak ada eksekusi otomatis; persetujuan tetap oleh admin lain.
- Dependensi `mcp>=2.0,<3` dan console script `onprem-ai-mcp`.
- `propose_automated_action` juga menerima `payload` untuk tiga aksi outbound
  dan memvalidasinya sebelum menulis antrean; tool tetap tidak mengeksekusi.
- `tests/test_mcp_server.py`: 20 tes tanpa database/Qdrant/model nyata
  (token, tier, payload aksi, batas input, kegagalan infrastruktur).
- Bagian **MCP (agent tooling)** di README dengan contoh konfigurasi Claude
  Desktop dan OpenCode.

### Batas yang dicatat

- Transport masih stdio lokal; belum ada OAuth, rate limit per agen, atau
  isolasi multi-tenant.
- Token terlihat oleh klien MCP dan model. Gunakan akun demo/terbatas, bukan
  token admin produksi.

### Hasil terukur (lokal, 2026-12-10)

- `python -m pytest tests -q`: **100 lulus** (91 unit + 9 integrasi).
- Uji protokol dengan klien MCP stdio nyata: `initialize` berhasil,
  `list_tools` mengembalikan tiga tool, `classify_lead_or_message` memberi label
  `harga`, dan `search_internal_sop` menjawab "Apa itu PVC Board?" dengan
  sitasi `produk.md` tier `public`.
- Pemanggilan pertama lebih lambat (sekitar 37 detik) karena model embedding
  dimuat dari disk; ini belum dioptimalkan.

## [0.8.0] - 2026-12-10

### Ditambahkan

- `PATCH /documents/{id}/tier` (admin): ubah tier satu dokumen **tanpa
  re-ingest**. PostgreSQL diperbarui lebih dulu, lalu payload `access_tier`
  di Qdrant disinkronkan lewat filter `source_file`.
- Tabel `document_tier_change`: riwayat tier lama -> baru, siapa yang mengubah,
  dan berapa titik Qdrant yang ikut berubah.
- **Veto akhir PostgreSQL** di jalur jawaban. Tepat sebelum jawaban disusun,
  sumber yang akan dipakai dicek ulang ke tabel `document`. Dokumen tak
  terdaftar, tier yang tidak diizinkan, atau query yang gagal membuat jawaban
  ditolak (fail-closed), sehingga payload Qdrant yang tertinggal tidak bisa
  meloloskan dokumen.
- Uji `tests/test_veto_akhir.py` (tanpa database) dan uji integrasi
  `test_ubah_tier_dan_veto_akhir_membaca_postgres`.
- Skenario red-team `DRIFT-1`: tier diubah di PostgreSQL tanpa menyentuh
  Qdrant; user public harus ditolak, lalu jawaban pulih setelah tier
  dikembalikan.

### Diubah

- Jalur ekstraktif (`answer.ask`) dan LLM (`generate.jawab_llm`,
  `generate.alirkan_llm`) sama-sama memakai veto akhir. Pada mode LLM, veto
  berjalan sebelum model menulis token pertama.
- `smoke_api.py` menguji PATCH tier: non-admin 403, admin 200 + jumlah titik,
  dokumen tak dikenal 404, tier tidak sah 422.
- Job CI `Docker compose end-to-end` menjalankan red-team terhadap
  PostgreSQL + Qdrant nyata, termasuk skenario drift tier.

### Dicoba dan tidak dipakai

- Cross-encoder ONNX `Xenova/bge-reranker-base` (quantized) sebagai gerbang
  answerability. Pada 23 pertanyaan, skor kelas jawaban dan penolakan
  tumpang tindih; tidak ada ambang yang memisahkan. Held-out "Berapa lama
  garansi produk?" justru mendapat skor +3,526, sedangkan jawaban sah
  "Mengapa disk harus dienkripsi?" -5,878. Model tidak diintegrasikan dan
  `onnxruntime` tidak menjadi dependensi. Detail dan cara reproduksi:
  `docs/ONNX_ANSWERABILITY.md`.

### Hasil terukur (lokal, 2026-12-10)

- `python -m pytest tests -q`: **83 lulus** dengan PostgreSQL (74 unit +
  9 integrasi).
- `python scripts/smoke_api.py`: **25/25 lulus**.
- `python scripts/eval_redteam.py`: **12/12 lulus**, termasuk `DRIFT-1`
  (`ditolak=True`, lalu `dipulihkan=True`).

## [0.7.0] - 2026-12-09

### Ditambahkan

- `POST /ask/stream`: jawaban mode `llm` sebagai Server-Sent Events
  (`meta` → `delta` → `selesai`, plus `galat`). Teks dikirim bertahap dan
  disensor dengan penahan 64 karakter sebelum dikirim. Detail, angka TTFT
  terukur, dan batasannya: `docs/STREAMING.md`.
- `scripts/stream_client.py` untuk mengukur TTFT dan melihat event.
- Job CI `Docker compose end-to-end`: menyalakan PostgreSQL + Qdrant,
  migrasi, ingest, seluruh tes, lalu `smoke_api.py`. Docker kini benar-benar
  dijalankan, bukan hanya divalidasi YAML.
- Uji unit `tests/test_streaming.py` (penolakan, event, sensor rahasia,
  kegagalan Ollama).
- GIF demo di `docs/assets/demo-flow.gif`, direkam dari server lokal: ACL,
  pemeriksaan SOP, deviasi, dan penolakan persetujuan sendiri.

### Diubah

- Rate limit login dipindah dari memori proses ke tabel `login_failure`:
  bertahan setelah restart dan berlaku lintas worker. Login sukses
  mengosongkan kuota IP; jendela 60 detik dihitung ulang saat dibaca.
- Penjaga input (`acl.periksa_input`) kini juga berlaku untuk mode `llm`;
  sebelumnya hanya jalur ekstraktif yang melewatinya.
- Mode `llm` sekarang menulis audit (`answered`, `not_found`, `blocked`,
  `error`) dan menyensor jawaban di dalam generator, bukan hanya di lapisan
  HTTP.
- Dokumentasi diposisikan sebagai dokumentasi produk: dokumen ringkasan
  dipindah dan diubah namanya menjadi `docs/PRODUCT_ONEPAGER.md`, dengan
  bagian pengguna, roadmap produk, dan penghapusan bagian yang tidak relevan
  dengan produk.
- Materi yang bukan bagian produk dikeluarkan dari repo: rencana belajar
  `docs/learning/` dipindah ke luar repo, dan contoh proxy Vercel
  `examples/vercel-proxy/` dihapus karena mengirim data lewat cloud (bertentangan
  dengan janji on-prem) dan memanggil endpoint yang sudah berubah.
- `docs/projects/` diperbarui: bahasa orang pertama dihapus, klaim usang
  (autentikasi, streaming) dikoreksi, dan referensi lowongan dihapus.
- Versi 0.7.0.

### Diperbaiki

- Pembacaan stream Ollama memakai `read1()`. Iterasi baris menunggu buffer
  penuh sehingga semua token terlihat datang sekaligus; TTFT pengukuran
  sebelumnya salah karena ini.

## [0.6.2] - 2026-12-09

### Diubah

- GitHub Actions dinaikkan ke versi mayor terbaru: `actions/checkout@v7` dan
  `actions/setup-python@v7`. Menghapus peringatan deprecation Node.js 20 di log
  CI. Keduanya berjalan di Node.js 24 (runner GitHub-hosted sudah memenuhi
  syarat minimum v2.327.1).
- Input yang dipakai workflow (`python-version`, `cache: pip`) masih didukung
  di v7; tidak ada input yang dihapus yang terdampak.

## [0.6.1] - 2026-12-09

### Ditambahkan

- Deretan **contoh pertanyaan** di `/demo` yang bisa diklik: tiga pertanyaan
  bertier restricted (hanya admin), dua yang dijawab untuk semua peran, dan
  satu yang memang tidak ada di dokumen sehingga ditolak untuk semua peran.

### Diperbaiki

- Tombol **Bandingkan** di `/demo` tidak melakukan apa pun karena tidak pernah
  dipasangi event listener. Halaman hanya menjalankan perbandingan sekali saat
  dibuka dengan `?demo=1`. Kini tombol dan tombol Enter berfungsi.
- Demo mengirim satu `/ask` tambahan tanpa token (401 di log) hanya untuk
  menyimpan riwayat. Panggilan itu dihapus; riwayat sekarang memakai hasil
  kedua kartu yang sudah terautentikasi.
- Label "confidence" selalu 0% karena server tidak mengirim
  `confidence_score`. Diganti menjadi **skor** retrieval (`skor_teratas`),
  supaya tidak menyiratkan probabilitas model.

## [0.6.0] - 2026-12-09

### Ditambahkan

- Endpoint `GET /notifications`: inbox polling yang merangkum deviasi terbuka
  milik pengguna, aksi yang masih menunggu keputusan, dan untuk admin, aksi
  pengguna lain yang menunggu persetujuan. Dihitung langsung dari tabel
  `deviation` dan `action_request`; tidak ada tabel notifikasi baru yang bisa
  basi.
- Uji integrasi untuk inbox dan eksekusi idempoten.
- `scripts/dev_up.ps1`: satu perintah untuk menyalakan PostgreSQL portable,
  migrasi, (opsional) rebuild Qdrant, lalu menjalankan API.

### Diubah

- Eksekutor `tutup_deviasi` kini idempoten: bila deviasi sudah `resolved`,
  approval mengembalikan `already_resolved` tanpa menimpa `resolved_at` atau
  catatan resolusi.
- Versi 0.6.0.

## [0.5.1] - 2026-12-09

### Diperbaiki

- Gerbang answerability durasi menolak jawaban yang benar secara kualitatif,
  mis. "Data lokal di browser bertahan sampai cache dibersihkan." untuk
  pertanyaan "Berapa lama data lokal di browser bertahan?". Penanda batas waktu
  (`sampai`, `hingga`, `selama`, `sejak`) kini diterima bila kalimatnya
  menyebut subjek yang ditanyakan. Ini mengembalikan set uji bersih ke 11/12
  (2/2 jebakan ditolak) dan set dev ke 7/7 (6/6 ditolak).
- Menghapus kode mati (`_DURASI_NAMA`, `_POLA_DURASI_PERTANYAAN`,
  `_ekstrak_tipe_durasi`) yang tidak lagi dipakai setelah penyederhanaan.
- Menambah `tests/test_answerability.py` (6 uji) agar perilaku durasi,
  termasuk batasnya, tidak berubah diam-diam.

Batas yang tetap berlaku: pertanyaan "Berapa lama garansi produk?" masih bisa
lolos bila konteks memuat angka durasi lain. Ini sengaja **tidak** ditutup
setelah set held-out dijalankan, agar angka held-out tetap bermakna.

## [0.5.0] - 2026-12-09

### Ditambahkan

- Modul kepatuhan SOP (`onprem_ai.compliance`): aturan yang disepakati di
  `data/compliance/rules.json`, evaluasi deterministik `wajib_ada`/`terlarang`,
  dan status `unclear` untuk hal yang harus direview manusia.
- Endpoint `/compliance/check`, `/compliance/checks`, dan detail temuan dengan
  sitasi `source_file` + `section_title`.
- Deviasi dan tindak lanjut: tabel `deviation` + `deviation_follow_up`, endpoint
  `/deviations` dan `/deviations/{id}/tindak-lanjut` dengan transisi status
  yang divalidasi.
- Aksi dengan persetujuan manusia: tabel `action_request` + `approval_event`,
  endpoint `/actions`, `/actions/{id}/approve`, `/actions/{id}/reject`.
  Pemohon tidak boleh menyetujui aksinya sendiri.
- Aksi deterministik `tutup_deviasi` dieksekusi dalam transaksi yang sama
  dengan keputusan approval.
- CLI `python -m onprem_ai compliance rules|check`.
- Uji `tests/test_compliance.py`, `tests/test_approval.py`, dan
  `tests/test_compliance_integration.py` (alur penuh, butuh PostgreSQL).
- Dokumen `docs/COMPLIANCE_APPROVAL.md` dan `docs/PRODUCT_ONEPAGER.md`.

### Diubah

- `requires-python` menjadi `>=3.12` agar konsisten dengan `numpy==2.5.3`.
- `requirements.txt` kini memuat `fastapi`, `uvicorn`, dan `psycopg` sehingga
  `pip install -r requirements.txt` cukup untuk menjalankan API.
- Versi paket diselaraskan ke 0.5.0 (sebelumnya README 0.4.1 vs paket 0.4.0).

### Keamanan

- Aturan disaring per tier user; aturan untuk dokumen tak terdaftar dianggap
  `restricted` (fail-closed).
- Transisi deviasi dan keputusan approval hanya lewat satu modul kebijakan
  yang diuji, bukan pengecekan ad-hoc di route.

## [0.4.0] - 2026-12-07

### Ditambahkan

- Autentikasi: login/logout, sesi Bearer token (hash SHA-256, TTL 8 jam),
  scrypt N=2^14, rate limit 5 percobaan/menit/IP.
- PostgreSQL: skema `app_user`, `user_session`, `document`, `audit_event`;
  migrasi dan seed metadata dokumen lewat `python -m onprem_ai db migrate`.
- CLI tunggal `python -m onprem_ai` (`serve`, `ingest`, `train-nlp`, `predict`,
  `db migrate`, `user ...`).
- Tier akses diambil dari role sesi; `user_tier` di body ditolak 400.
- Audit setiap permintaan `/ask` (hasil, alasan, sumber, skor, latensi).
- Endpoint `/documents`, `/auth/me`, `/auth/logout`, `/audit` (admin).
- Uji: `tests/` (pytest, unit + integrasi) dan `scripts/smoke_api.py` (18 kasus).
- `scripts/verify.ps1`, CI GitHub Actions, `SECURITY.md`, `CONTRIBUTING.md`.

### Diubah

- Struktur repo: `project-rag/`, `project-nlp/`, `lesson01/` dipindah ke
  `src/onprem_ai/`, `scripts/`, `docs/`.
- Endpoint `/ask` dan `/classify` sekarang membutuhkan token.
- Dokumentasi ditulis ulang sebagai dokumentasi produk.

### Keamanan

- Penjaga input menolak permintaan nilai token/API key (celah ditemukan lewat
  uji red-team: "Berapa nilai token aksesnya?").
- Dokumen tanpa metadata tier dianggap `restricted` (fail-closed).

## [0.3.0] - 2026-12-06

### Ditambahkan

- Qdrant sebagai vector store opsional dengan filter `access_tier` di dalam
  query; paritas 12/12 dengan backend numpy.
- ACL per tier (`public` / `restricted`) dan uji red-team 11/11.

## [0.2.0] - 2026-12-05

### Ditambahkan

- Retrieval hybrid: embedding model2vec + TF-IDF + cakupan kata IDF + cocok
  judul.
- Chunking mengikuti judul Markdown; sitasi wajib pada jawaban.
- Generator opsional Ollama `qwen2.5:1.5b` (benchmark: 9/12, ~15 detik/soal).

### Dicatat

- Reranker learning-to-rank diuji dan tidak dipakai: 12/12 → 10/12.

## [0.1.0] - 2026-12-04

### Ditambahkan

- Klasifikasi catatan kunjungan (5 label), TF-IDF + Logistic Regression.
- RAG ekstraktif awal, evaluasi set pengembangan, dan endpoint demo.
