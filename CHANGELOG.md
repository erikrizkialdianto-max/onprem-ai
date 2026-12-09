# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id/1.1.0/) dan
[Semantic Versioning](https://semver.org/lang/id/).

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
