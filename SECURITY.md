# Keamanan

## Versi yang didukung

| Versi | Didukung |
|---|---|
| 0.9.x | Ya |
| < 0.9 | Tidak |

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
| Kredensial akun | Brute force, credential stuffing | scrypt N=2^14, rate limit 5 kegagalan/menit/IP di PostgreSQL (tahan restart, lintas worker), pesan error seragam |
| Token sesi | Pencurian token, sesi menggantung | Token 32 byte, disimpan sebagai hash SHA-256, TTL 8 jam, dicabut saat logout/disable/ganti password |
| Rahasia sistem | Prompt injection meminta `.env`/API key | Penjaga pola pada input, sensor ulang pada output, audit penolakan |
| Jejak aktivitas | Penyangkalan akses | `audit_event` mencatat hasil dan alasan setiap permintaan `/ask` |
| Token di klien MCP | Token terlihat oleh model/klien MCP | Token diverifikasi ulang ke tabel `session`; tier dari token; tool aksi hanya membuat `pending`, tidak mengeksekusi |

Di luar cakupan (belum ada):

- SSO/OIDC, MFA, dan manajemen sesi lintas perangkat.
- Enkripsi at-rest untuk PostgreSQL dan index retrieval.
- Isolasi multi-tenant.
- Rotasi kunci enkripsi.
- OAuth dan rate limit per agen untuk MCP; token MCP masih dipakai bersama
  oleh klien dan model.

## Praktik deployment

1. `DATABASE_URL` memakai password acak, bukan `onprem`/`onprem` contoh.
2. API di belakang reverse proxy TLS; jangan expose port 8788 langsung ke
   internet.
3. Jalankan sebagai user OS tanpa hak admin.
4. Batasi akses file `.env` (ACL OS) dan jangan commit.
5. Backup `pg_dump` terjadwal; uji restore, bukan hanya membuat dump.
6. Periksa `/audit` berkala untuk pola penolakan yang tidak wajar.
