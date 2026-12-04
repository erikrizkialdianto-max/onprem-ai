# FAQ Operasional

## Bagaimana cara kerja sinkronisasi data?
Aplikasi menyimpan data di browser terlebih dahulu. Saat tombol sinkronisasi
ditekan, data dikirim ke Google Sheet melalui API. Bila koneksi terputus, data
masuk antrean offline dan dikirim ulang otomatis ketika koneksi pulih.

## Mengapa data tidak muncul di dashboard?
Periksa tiga hal: koneksi internet, status badge sinkronisasi, dan apakah tab
Google Sheet memakai skema kolom terbaru. Bila skema lama, jalankan fungsi
setupAllSheets di Apps Script lalu deploy ulang.

## Bagaimana melindungi kredensial API?
Token dan URL Apps Script disimpan sebagai environment variable di server.
Browser tidak pernah menerima nilai token. Jangan pernah menaruh token di file
JavaScript yang dikirim ke browser.

## Berapa lama data disimpan?
Data lokal di browser bertahan sampai cache dibersihkan. Data utama tersimpan
di Google Sheet dan dapat dipulihkan dengan tombol tarik data.

## Bagaimana menangani toko yang menolak?
Catat alasan penolakan apa adanya, beri label tidak_minat, dan keluarkan dari
pipeline aktif. Toko dapat ditinjau ulang setelah tiga bulan.

## Siapa yang meninjau catatan kunjungan?
Manajer meninjau catatan berlabel harga dan kompetitor setiap hari Senin.
Catatan berlabel closing diproses oleh tim administrasi untuk pembuatan invoice.
