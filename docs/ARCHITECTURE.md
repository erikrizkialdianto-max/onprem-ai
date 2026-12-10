# Arsitektur

## Tujuan desain

1. **Data tidak keluar dari mesin.** Tidak ada panggilan ke API model eksternal.
2. **Akses ditegakkan di sumber data**, bukan setelah jawaban jadi.
3. **Setiap keputusan bisa dipertanggungjawabkan** (sitasi + audit).
4. **Jalan tanpa GPU dan tanpa layanan berbayar.**
5. **Gagal ke arah aman.** Metadata hilang = akses ditolak.

## Komponen

| Modul | Tanggung jawab | File kunci |
|---|---|---|
| `onprem_ai.api` | Endpoint HTTP, dependency auth, rate limit login | `api/server.py` |
| `onprem_ai.auth` | Hash password, pembuatan user, sesi token, role → tier | `auth/passwords.py`, `auth/service.py` |
| `onprem_ai.db` | Pool koneksi, skema, migrasi, query | `db/connection.py`, `db/migrate.py`, `db/repository.py` |
| `onprem_ai.rag` | ACL, ingest, retrieval, jawaban, redaksi, Qdrant | `rag/acl.py`, `rag/retrieval.py`, `rag/answer.py` |
| `onprem_ai.nlp` | Training dan inference klasifikasi | `nlp/train.py`, `nlp/model.py` |
| `onprem_ai.settings` | Satu sumber konfigurasi + path absolut | `settings.py` |
| `onprem_ai.__main__` | CLI tunggal | `__main__.py` |
| `onprem_ai.mcp_server` | Adapter MCP (stdio/SSE/streamable-http) + rate limit per token lintas worker (PostgreSQL) | `mcp_server.py` |
| `onprem_ai.outbound` | Artefak aksi setelah approval: PDF, `.ics`, webhook | `outbound/quotation.py`, `outbound/appointment.py`, `outbound/webhook.py`, `outbound/executor.py` |

## Alur permintaan `/ask`

```
1. Bearer token ──▶ auth.user_dari_token()
   - hash SHA-256 token → user_session.token_hash
   - cek revoked_at IS NULL, expires_at > now(), app_user.is_active
   - hasil: {email, role, tier, expires_at}

2. acl.set_tier_map(repository.dokumen_tier())
   - kebijakan tier selalu dibaca ulang dari tabel `document`
   - dokumen tak terdaftar → "restricted" (fail-closed)

3. acl.periksa_input(pertanyaan)
   - prompt injection, dump massal, permintaan kredensial
   - ditolak → audit outcome="blocked"

4. Retrieval
   - numpy: skor semua chunk, lalu buang chunk yang tier-nya tidak terlihat
   - Qdrant: filter access_tier DI DALAM query
   - tier public melihat {public}; restricted/admin melihat {public, restricted}

5. Veto akhir PostgreSQL (acl.veto_akhir)
   - sumber yang akan dipakai dicek ulang ke tabel `document`
   - tidak terdaftar / tier menolak / query gagal: jawaban ditolak
   - berjalan sebelum model LLM menulis token pertama

6. Penyusunan jawaban
   - ambil kalimat paling relevan dari chunk teratas
   - sertakan sitasi [sumber.md]
   - tidak ada bukti cukup → outcome="not_found", bukan mengarang

7. acl.redaksi(jawaban)
   - sensor pola API key, private key, path absolut

8. repository.catat_audit(...)
   - pertanyaan, role, outcome, reason, sources, top_score, latency_ms
```

## Adapter MCP

`mcp_server.py` tidak menduplikasi logika dan tidak memanggil HTTP loopback.
Tool memanggil service layer yang sama dengan API:

```
search_internal_sop      -> auth.user_dari_token -> answer.ask(channel="mcp")
classify_lead_or_message -> auth.user_dari_token -> nlp.klasifikasi
propose_automated_action -> auth.user_dari_token -> repository.buat_action_request
```

Untuk tiga tipe outbound, `propose_automated_action` menerima `payload` dan
memanggil `outbound.executor.validasi` sebelum menulis antrean. Eksekusinya
tetap tidak pernah dari MCP.

Konsekuensinya, filter tier, veto akhir PostgreSQL, audit, dan aturan
persetujuan tetap satu sumber kebenaran. Tool aksi hanya menulis status
`pending`; tidak ada executor yang dipanggil dari MCP.

## Alur aksi outbound

```
POST /actions            -> validasi payload (PDF/ICS/webhook) -> status pending
POST /actions/{id}/approve (admin lain)
  -> repository.putuskan_action_request()  [transaksi: status + approval_event]
  -> commit
  -> outbound.executor.eksekusi()          [di luar transaksi]
       buat_penawaran      -> PDF lokal + INSERT quotation
       jadwalkan_kunjungan -> cek slot + INSERT appointment + .ics
       kirim_webhook       -> INSERT outbound_delivery + POST HMAC
  -> action_request.executed_at / execution_note
```

Mengapa dipisah: menulis file dan memanggil jaringan bisa lambat/gagal. Kalau
dilakukan di dalam transaksi approval, baris `action_request` terkunci dan
kegagalan jaringan bisa membatalkan keputusan yang sudah sah. Dengan pemisahan
ini, approval tetap tersimpan; kegagalan dicatat dan bisa di-retry lewat
`POST /actions/{id}/execute`.

Idempotensi:

- `quotation.action_id`, `appointment.action_id`, dan `outbound_delivery.action_id`
  semuanya `UNIQUE`. Satu aksi tidak bisa menghasilkan dua artefak.
- `appointment.mulai` `UNIQUE` mencegah dua kunjungan pada jam yang sama.
- Webhook memakai `X-Onprem-Idempotency-Key: aksi-<id>` sehingga penerima bisa
  membuang duplikat.
- `executed_at IS NULL` menjadi penanda eksekusi pertama; retry mengembalikan
  artefak lama (`idempoten`).

## Skor retrieval

```
skor = 0.55 × cosine(embedding) + 0.20 × cosine(tfidf)
     + 0.20 × cakupan_kata(IDF) + 0.05 × cocok_judul
```

- **Embedding**: model2vec `potion-multilingual-128M`, vektor statis 256 dimensi.
  Tidak ada inferensi transformer saat query.
- **TF-IDF**: kata 1–2 gram + karakter 3–5 gram; kuat untuk istilah persis
  (`setupAllSheets`, `138.000`, `MFA`).
- **Cakupan kata IDF**: kata khas lebih menentukan daripada kata umum.
- **Cocok judul**: dorongan kecil bila judul chunk memuat kata kunci.

Chunking mengikuti heading Markdown, sehingga satu chunk = satu topik, bukan
potongan 500 karakter buta.

## Model data

```
document(source_file PK, title, access_tier, owner,
         classification, valid_until, updated_at)

document_tier_change(id PK, ts, source_file, tier_lama, tier_baru,
                     changed_by, role, titik_qdrant)

app_user(id PK, email UNIQUE, password_hash, role, is_active, created_at)

user_session(id PK, user_id FK, token_hash UNIQUE,
             created_at, expires_at, revoked_at, ip, user_agent)

audit_event(id PK, ts, user_email, role, question,
            outcome, reason, sources[], top_score, latency_ms, channel)

action_request(id PK, requested_by, action_type, payload JSONB, reason,
               status pending|approved|rejected, decided_by, decided_at,
               decision_note, executed_at, execution_note)

quotation(action_id UNIQUE FK, nomor UNIQUE, pelanggan, items JSONB,
          subtotal, diskon, total, file_path, sha256)

appointment(action_id UNIQUE FK, mulai UNIQUE, selesai, pelanggan,
            lokasi, catatan, ics_path, sha256)

outbound_delivery(action_id UNIQUE FK, event, url, idempotency_key UNIQUE,
                  status pending|sent|failed, attempts,
                  response_status, response_body, error, signature, sent_at)
```

- `role`: `public` | `restricted` | `admin`.
- `tier`: `public` → `public`; `restricted` dan `admin` → `restricted`.
- `audit_event.outcome`: `answered` | `not_found` | `blocked`.

## Keputusan desain dan alasannya

| Keputusan | Alasan | Konsekuensi |
|---|---|---|
| Embedding statis, bukan transformer | Tanpa GPU, latensi rendah, dependensi kecil | Parafrase jauh lebih lemah dari model besar |
| Jawaban ekstraktif sebagai default | Tidak berhalusinasi angka; bisa disitasi | Kalimat kurang natural |
| Filter tier di query Qdrant | Dokumen terlarang tidak pernah jadi kandidat | Butuh payload index; backend numpy harus memfilter manual |
| Veto akhir dari PostgreSQL | Payload Qdrant bisa tertinggal setelah tier diubah | Satu query ringan per jawaban; PostgreSQL wajib hidup |
| Tier dari sesi, bukan body | Mencegah eskalasi hak akses | Semua klien wajib login |
| Audit mencatat penolakan | Penolakan juga sinyal (serangan/salah paham) | Tabel tumbuh; butuh retensi |
| PostgreSQL, bukan SQLite | Concurrent write, tipe array, waktu | Operasional lebih berat |
| Eksekusi outbound di luar transaksi approval | File/jaringan tidak boleh mengunci DB atau membatalkan approval | Butuh retry manual; status eksekusi terpisah dari status approval |
| Webhook default mati + allowlist | Mencegah SSRF dan pengiriman tak sengaja | Integrasi harus dikonfigurasi eksplisit |

## Kegagalan yang sudah diketahui

- Penjaga input berbasis regex: parafrase baru bisa lolos.
- Answerability heuristik: dua jebakan pada set bersih lolos.
- Rate limit login disimpan di tabel `login_failure`: bertahan setelah restart dan berlaku lintas worker, tetapi kuota dibagi per IP (pengguna di balik NAT berbagi kuota).
- Qdrant mode lokal memakai lock file: satu proses saja.
- Aksi outbound yang gagal tidak di-retry otomatis; admin harus memanggil
  `POST /actions/{id}/execute`. Belum ada worker antrean.
- Webhook tidak melakukan verifikasi balik ke penerima; tanda tangan hanya
  membuktikan asal dan integritas body.
- Belum ada retensi otomatis untuk `audit_event` dan `user_session` kedaluwarsa.
