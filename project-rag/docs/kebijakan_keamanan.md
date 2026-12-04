# Kebijakan Keamanan Dasar Sistem AI Lokal

## Prinsip umum
Sistem AI lokal tidak boleh diakses dari internet publik tanpa lapisan
autentikasi. Semua akses harus melewati jaringan internal, VPN, atau gateway
yang memiliki kontrol akses.

## Fase 0 - Baseline keamanan sebelum model dijalankan
1. Segmentasi jaringan menggunakan VLAN terpisah untuk server AI.
2. Enkripsi disk penuh wajib aktif, termasuk FileVault pada perangkat Mac.
3. Autentikasi multifaktor (MFA) dan single sign-on (SSO) wajib untuk semua
   akun administrator.
4. Akun administrator harus terpisah dari akun harian.
5. Firewall menolak semua koneksi masuk secara default, kecuali port yang
   secara eksplisit diizinkan.
6. VPN wajib untuk akses jarak jauh.
7. Backup terjadwal dan teruji restore minimal sebulan sekali.
8. Semua rahasia disimpan di secrets vault, bukan di dalam kode atau file
   konfigurasi yang di-commit ke Git.

## Fase 1 - Inferensi lokal
Model dijalankan di server sendiri menggunakan llama.cpp atau MLX. Tidak ada
pengguna eksternal pada fase ini. Latensi diukur dan dicatat sebagai baseline.

## Fase 2 - RAG aman
Retrieval menggunakan Qdrant sebagai vector database dan PostgreSQL untuk
metadata. Dokumen dipindai sebelum masuk, hak akses diwarisi dari sumber, dan
setiap jawaban wajib menyertakan sitasi ke dokumen asal.

## Fase 3 sampai 5 - Agent dan otomasi
Agent pada fase awal hanya boleh membaca, tidak boleh melakukan aksi. Aksi
tulis seperti draft email, proposal CRM, atau pembuatan tugas wajib melalui
persetujuan manusia. Otomasi penuh hanya untuk aksi deterministik berisiko
rendah.

## Fase 6 - Pengujian dan red team
Pengujian wajib mencakup prompt injection, cross-tier retrieval, lampiran
berbahaya, penyalahgunaan API, agent loop, kebocoran kredensial, dan upaya
eksfiltrasi data.

## Larangan
- Dilarang mengirim data internal ke layanan AI publik tanpa persetujuan.
- Dilarang menyimpan token API di kode frontend.
- Dilarang memberikan akses administrator kepada akun layanan otomatis.
