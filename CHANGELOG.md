# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id/1.1.0/) dan
[Semantic Versioning](https://semver.org/lang/id/).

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
- Dokumentasi ditulis ulang sebagai dokumentasi produk, bukan portofolio.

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
