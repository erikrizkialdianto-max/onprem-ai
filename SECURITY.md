# Keamanan

## Versi yang didukung

| Versi | Didukung |
|---|---|
| 0.11.x | Ya |
| < 0.11 | Tidak |

## Melaporkan kerentanan

Jangan membuka issue publik untuk masalah keamanan. Kirim laporan ke
**erikrizkialdianto@gmail.com** dengan:

- deskripsi masalah dan dampaknya,
- langkah reproduksi (perintah atau request),
- versi/commit yang diuji.

Target respons: 3 hari kerja untuk konfirmasi, 14 hari untuk perbaikan atau
rencana mitigasi. Bila kamu ingin kredit publik, sebutkan nama yang dipakai.

## Model ancaman

Sistem ini dirancang untuk satu organisasi, di jaringan internal, dengan
dokumen yang tidak boleh keluar dari mesin.

| Aset | Ancaman | Kontrol |
|---|---|---|
| Dokumen `restricted` | Pengguna `public` membaca lewat retrieval | Filter tier dikirim ke sumber (Qdrant) / difilter sebelum scoring (numpy); fail-closed untuk metadata kosong |
| Payload tier tertinggal | Tier diubah tanpa re-ingest, Qdrant masih meloloskan dokumen | Veto akhir membaca ulang `document` tepat sebelum jawaban disusun; query gagal = tolak |
| Metadata tier | Klien memalsukan tier lewat body | `user_tier` di body ditolak 400; tier hanya dari `role` sesi |
| Kredensial akun | Brute force, credential stuffing | scrypt N=2^14, rate limit 5 kegagalan/menit/IP **dan** per akun (email di-hash SHA-256) di PostgreSQL (tahan restart, lintas worker), pesan error seragam; login sukses hanya menghapus pasangan (IP, akun) itu |
| IP proxy dipalsukan | Klien memasang X-Forwarded-For untuk menghindari batas per-IP | Header proxy hanya dipercaya bila `TRUST_PROXY_HEADERS` aktif di belakang reverse proxy yang menimpanya |
| Token sesi | Pencurian token, sesi menggantung | Token 32 byte, disimpan sebagai hash SHA-256, TTL 8 jam, dicabut saat logout/disable/ganti password; pengguna dapat melihat (`GET /auth/sessions`) dan mencabut sesi per perangkat (`DELETE /auth/sessions/{id}`, hanya milik sendiri) |
| Rahasia sistem | Prompt injection meminta `.env`/API key | Penjaga pola pada input, sensor ulang pada output, audit penolakan |
| Jejak aktivitas | Penyangkalan akses | `audit_event` mencatat hasil dan alasan setiap permintaan `/ask` |
| Token di klien MCP | Token terlihat oleh model/klien MCP | Token diverifikasi ulang ke tabel `session`; tier dari token; tool aksi hanya membuat `pending`, tidak mengeksekusi |
| Webhook keluar (SSRF) | URL diarahkan ke metadata cloud/alamat internal | Origin wajib di `OUTBOUND_WEBHOOK_ALLOWLIST`; host yang resolve ke privat/loopback/link-local/reserved ditolak; redirect ditolak; default mati |
| Webhook dipalsukan/diulang | Penerima menerima request palsu atau ganda | HMAC-SHA256 atas `<timestamp>.<body>`, header `X-Onprem-Signature`; idempotency key `aksi-<id>` unik |
| Artefak penawaran | PDF berisi data pelanggan terbaca pihak lain | Disimpan di `OUTBOUND_DIR` (default `storage/outbound`), unduhan hanya admin/approver/pemohon; atur ACL direktori |
| Eksekusi ganda | Klik setujui/retry menggandakan PDF, booking, atau webhook | `UNIQUE action_id` di ketiga tabel; `slot` unik; executor idempoten |
| Persetujuan disalahgunakan | Approver menyetujui aksi sendiri / staf biasa mengeksekusi outbound | Role `approver` hanya untuk approve/reject/execute dan antrean tenant-nya; pemohon ditolak selalu; ubah tier dan audit global tetap khusus `admin` |
| Rantai pasok Python | Dependensi berubah diam-diam / kerentanan transitive | `uv.lock` + `requirements.lock` berhash; CI memakai `--frozen`; workflow Security menjalankan CodeQL dan `pip-audit` |

Di luar cakupan (belum ada):

- SSO/OIDC dan MFA. (Manajemen sesi lintas perangkat sebagian tersedia:
  daftar/cabut sesi milik sendiri; belum ada persetujuan perangkat baru.)
- Enkripsi at-rest untuk PostgreSQL dan index retrieval.
- Isolasi multi-tenant fisik dan enkripsi per tenant (isolasi logis `tenant_id` sudah ada; lihat README).
- Rotasi kunci enkripsi.
- OAuth dan rate limit per agen untuk MCP; token MCP masih dipakai bersama
  oleh klien dan model.

## Praktik deployment

1. `DATABASE_URL` memakai password acak, bukan `onprem`/`onprem` contoh.
2. API di belakang reverse proxy TLS; jangan expose port 8788 langsung ke
   internet.
3. Jalankan sebagai user OS tanpa hak admin.
4. Batasi akses file `.env` (ACL OS) dan jangan commit.
5. Backup `pg_dump` terjadwal (lihat `scripts/backup_postgres.ps1`); uji restore, bukan hanya membuat dump.
6. Periksa `/audit` berkala untuk pola penolakan yang tidak wajar.
7. Isi `OUTBOUND_WEBHOOK_ALLOWLIST` seperlunya dan simpan
   `OUTBOUND_WEBHOOK_SECRET` (minimal 16 karakter) hanya di environment/server,
   bukan di repo. Kosongkan allowlist untuk mematikan webhook.
8. Batasi ACL `storage/outbound/` karena PDF/ICS memuat nama dan kontak
   pelanggan. Backup direktori ini bersama database bila artefak ingin disimpan.
9. Verifikasi tanda tangan webhook di sisi penerima dan tolak timestamp yang
   terlalu lama; pengiriman ulang memakai idempotency key yang sama.
