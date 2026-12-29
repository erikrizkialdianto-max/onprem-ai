# Portofolio Bukti RPL — On-Prem AI

**Pemohon:** Erik Rizki Aldianto  
**Mata kuliah sasaran utama:** Metodologi Penelitian dan Pengembangan (STI249053, 3 SKS) — S1 Teknologi Informasi STIMATA  
**Repo bukti:** `onprem-ai` (MIT, publik)  
**Berkas utama:** `docs/PENELITIAN.md`, `docs/PROPOSAL_PENELITIAN.md`, `scripts/eval_stats.py`, `tests/test_eval_stats.py`  
**Tanggal verifikasi angka:** 18 Desember 2026

> **Pernyataan kejujuran.** Portofolio ini memetakan bukti yang benar-benar ada di repo ke kriteria capaian pembelajaran. Angka diambil dari keluaran skrip pada tanggal verifikasi dan dibatasi pada data yang dijelaskan. Dokumen ini **bukan** klaim bahwa seluruh CPMK otomatis terpenuhi; penilaian akhir tetap berada pada asesor RPL STIMATA. Jangan mengutip angka tanpa batasannya.

> **Catatan rekonstruksi.** Naskah laporan dan proposal disusun setelah eksperimen dijalankan; seminar proposal belum dilaksanakan. Bukti yang dipetakan di sini adalah artefak yang dapat diperiksa di repo.

---

## 1. Ringkasan bukti utama

| Artefak | Isi | Keterkaitan CPMK |
|---|---|---|
| `docs/PENELITIAN.md` | Laporan penelitian lengkap: abstrak, Bab 1–6, daftar pustaka, lampiran perintah dan pemetaan CPMK | CPMK 1–5 |
| `docs/PROPOSAL_PENELITIAN.md` | Proposal penelitian (latar belakang, rumusan masalah, hipotesis, metodologi, jadwal, pustaka) + bank pertanyaan mempertahankan proposal | CPMK 2, 4, 5 |
| `scripts/eval_stats.py` | CI bootstrap, interval Wilson, uji McNemar eksak, statistik latensi, perbandingan pipeline vs baseline | CPMK 1, 4, 5; bukti pendukung statistika |
| `tests/test_eval_stats.py` | Enam test fungsi statistik murni (tanpa DB/jaringan) | CPMK 5; reliabilitas artefak |
| `scripts/eval_classification.py`, `scripts/eval_retrieval_benchmark.py`, `scripts/eval_rag_large.py` | Skrip evaluasi yang dipakai ulang dan diperiksa | CPMK 1, 4, 5 |
| `README.md`, `docs/ARCHITECTURE.md`, `CHANGELOG.md` | Dokumentasi arsitektur, batasan terbuka, dan riwayat perubahan | CPMK 1, 5 |
| `.github/workflows/ci.yml`, `scripts/verify.ps1` | Otomatisasi test/lint dan verifikasi ulang klaim | CPMK 5 |

---

## 2. Pemetaan CPMK STI249053 ke bukti

Kriteria CPMK dirumuskan ulang secara ringkas dari Form 3a resmi STI249053; rumusan lengkap tetap mengikuti formulir resmi.

| CPMK (ringkasan) | Bukti spesifik di repo | Cara menunjukkan saat asesmen |
|---|---|---|
| 1. Konsep dasar metodologi penelitian | `docs/PENELITIAN.md` Bab 2 (DSR, RAG, hybrid retrieval, groundedness, klasifikasi, uji statistik) dan Bab 3 (desain, variabel, definisi operasional, prosedur); `docs/PROPOSAL_PENELITIAN.md` Bagian 4–5 | Jelaskan perbedaan penelitian eksploratif, eksperimental, dan design science; tunjukkan bagaimana variabel dan metrik didefinisikan (naskah disusun retrospektif setelah eksperimen; bukan pra-registrasi) |
| 2. Menyusun proposal penelitian TI dan mempertahankannya dalam seminar proposal (proposal tersedia; **seminar proposal belum dilaksanakan**; naskah disusun setelah eksperimen) | `docs/PROPOSAL_PENELITIAN.md` lengkap (rumusan masalah, H0/H1, metodologi, jadwal, pustaka) dan Lampiran B (bank pertanyaan dan poin jawaban) | Presentasikan proposal 8–10 menit; jawab pertanyaan pada Lampiran B; akui batasan korpus/dataset |
| 3. Menemukan permasalahan penelitian | Subbab 1.1–1.2 `PENELITIAN.md`; bukti kegagalan di Subbab 4.2 (enam kasus held-out), Subbab 4.3 (label usang dan kegagalan answerability), Subbab 4.7 (hasil negatif reranker/ONNX/LLM); riwayat perbaikan di `CHANGELOG.md` dan commit repo | Tunjukkan bagaimana masalah ditemukan dari kegagalan nyata (bukan sekadar keinginan membuat aplikasi), lalu bagaimana masalah dirumuskan ulang menjadi pertanyaan yang dapat diukur |
| 4. Cara berpikir ilmiah dan menuangkan ide | Bab 3 (H0/H1, baseline, kontrol biji acak, metrik operasional), Subbab 4.1–4.5 (hasil + CI), Subbab 4.4 (McNemar p = 0,581; klaim tidak signifikan), Bab 5 (ancaman validitas, hasil negatif tidak dihapus), Lampiran D batas klaim | Tunjukkan satu tabel hasil dan jelaskan mengapa klaim dibatasi; bandingkan hasil dev vs held-out; jelaskan mengapa baseline yang hampir setara mengubah kesimpulan |
| 5. Usulan/proposal sistematis (pendahuluan, pembahasan, penutup, lampiran, kaidah tulisan ilmiah) | Struktur `PENELITIAN.md`: abstrak → Bab 1–6 → daftar pustaka → Lampiran A–D. Struktur `PROPOSAL_PENELITIAN.md`: latar belakang → rumusan masalah → tujuan → pustaka → metodologi → luaran → pustaka → lampiran. Perintah reproduksi tercantum di Lampiran A laporan | Tunjukkan alur dari rumusan masalah ke metode, hasil, pembahasan, kesimpulan; tunjukkan lampiran perintah yang memungkinkan penguji menjalankan ulang |

---

## 3. Daftar angka yang dapat diverifikasi

Semua angka di bawah ini berasal dari lingkungan Python 3.14.7, NumPy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1, SciPy 1.18.1 pada 18 Desember 2026. Kolom perintah dapat dijalankan dari akar repo.

| Klaim | Angka | Perintah |
|---|---|---|
| Benchmark retrieval — Hit@1 | 82,6% (CI Wilson 69,3–90,9%), n=46 | `python scripts\eval_stats.py` |
| Benchmark retrieval — Hit@3 / Hit@5 | 100% / 100% (CI Hit@5 92,3–100,0%) | `python scripts\eval_retrieval_benchmark.py`, `eval_stats.py` |
| Benchmark retrieval — MRR | 0,909 (CI bootstrap 0,851–0,964) | `python scripts\eval_stats.py` |
| Benchmark retrieval — answerable recall | 95,7% (CI 85,5–98,8%) | `python scripts\eval_stats.py` |
| Benchmark retrieval — abstention precision | 100% (CI 72,2–100,0%), n=10 | `python scripts\eval_stats.py` |
| RAG 132 — dev | 93/93 (100%) | `python scripts\eval_rag_large.py --split dev` |
| RAG 132 — held-out | 33/39 (84,6%): jawab 23/27, tolak 3/5, jebakan 3/3, lintas tier 4/4; recall@1 96,3%, recall@3 100%; kebocoran tier 0 | `python scripts\eval_rag_large.py --split heldout --verbose` |
| Answerability dev | 7/7 jawaban benar; 6/6 penolakan benar | `python scripts\eval_answerability_dev.py` |
| Answerability held-out | 3/5 jawaban benar; 4/5 penolakan benar (satu label usang) | `python scripts\eval_answerability_heldout.py` |
| Set bersih | 12/12 jawaban benar (100%); 2/2 jebakan ditolak (100%) | `python scripts\eval_bersih.py` |
| Klasifikasi — klasifikasi penuh | Akurasi 84,4% (CI 79,5–89,3%); F1-macro 0,843 (CI 0,792–0,891) | `python scripts\eval_classification.py`, `eval_stats.py` |
| Klasifikasi — baseline unigram | Akurasi 82,9% (CI 77,6–87,8%); F1-macro 0,829 (CI 0,771–0,876) | `python scripts\eval_stats.py` |
| Klasifikasi — repeated 5×5 CV | Akurasi 82,6% ± 1,8%; F1-macro 0,826 ± 0,019 | `python scripts\eval_stats.py` |
| Klasifikasi — uji McNemar eksak | b=8, c=5, p=0,581 (tidak signifikan pada α=0,05) | `python scripts\eval_stats.py` |
| Latensi in-process `jawab()` | mean 14,1 ms; median 13,1 ms; p95 31,3 ms; n=56 | `python scripts\eval_stats.py` |
| Test fungsi statistik | 6 passed | `python -m pytest tests\test_eval_stats.py -q` |
| Unit test (tanpa PostgreSQL) | 165 passed, 12 skipped (12 test integrasi dijalankan di CI dengan PostgreSQL) | `python -m pytest tests -q` |

Catatan pembacaan angka:

- **Dev vs held-out tidak boleh digabung.** Dev 100% adalah hasil setelah aturan dikembangkan pada dev; held-out 84,6% adalah estimasi yang lebih jujur. Laporan tidak menyetel ulang held-out.
- **CI lebar pada n kecil.** Abstention precision 100% memiliki batas bawah Wilson 72,2% karena n=10; ini bukan bukti presisi tinggi.
- **McNemar tidak signifikan.** Pipeline penuh tidak boleh diklaim lebih unggul dari baseline unigram pada dataset ini.
- **Latensi bukan latensi API.** Pengukuran in-process pada satu mesin; tidak mencakup jaringan, autentikasi, PostgreSQL, Qdrant, atau beban konkuren.

---

## 4. Demonstrasi 10–15 menit saat asesmen

1. **Konteks masalah (2 menit).** Buka `docs/PENELITIAN.md` Subbab 1.1–1.2. Jelaskan dua masalah: peringkat retrieval dan answerability; sebut batas korpus 6 dokumen/36 chunk serta data sintetis.
2. **Rancangan (3 menit).** Tunjukkan `docs/PROPOSAL_PENELITIAN.md` Bagian 5: variabel, H0/H1, baseline, metrik, prosedur statistik.
3. **Hasil (4 menit).** Tunjukkan tabel Subbab 4.1, 4.2, dan 4.4. Tekankan:
   - Hit@5 100% tetapi Hit@1 82,6% dan parafrase 66,7%;
   - dev 93/93 vs held-out 33/39 (84,6%) dan enam kegagalan;
   - klasifikasi 84,4% vs baseline 82,9%, McNemar p = 0,581.
4. **Reproduksi (2–3 menit).** Jalankan `python scripts\eval_stats.py` dan `python -m pytest tests\test_eval_stats.py -q` (atau tunjukkan keluaran tersimpan). Tunjukkan `scripts/eval_stats.py` dan `tests/test_eval_stats.py`.
5. **Refleksi metodologis (2 menit).** Buka `PENELITIAN.md` Bab 5 (ancaman validitas) dan Lampiran D (batas klaim). Sebutkan hasil negatif (reranker, ONNX, LLM lokal) dan agenda lanjutan.

**Pertanyaan yang perlu siap dijawab:** lihat Lampiran B `docs/PROPOSAL_PENELITIAN.md`; tambahan:

- *Mengapa memilih bootstrap dan Wilson?* — Wilson untuk proporsi biner pada n kecil/proporsi ekstrem; bootstrap percentile untuk metrik kontinu/rata-rata. Keduanya dilaporkan dengan keterbatasan out-of-fold yang tidak sepenuhnya independen.
- *Mengapa memakai McNemar dan bukan t-test?* — Prediksi kedua model berasal dari data uji yang sama (berpasangan) dan keluarannya biner benar/salah; McNemar berfokus pada pasangan diskordan.
- *Apa bukti bahwa ini karya sendiri?* — Riwayat commit publik, kode, data, dan skrip dapat diperiksa; dokumen menjelaskan keputusan dan batasan secara konsisten.

---

## 5. Bukti pendukung untuk mata kuliah lain (bukan klaim utama)

Bukti berikut relevan untuk MK lain, tetapi **belum tentu memenuhi seluruh CPMK MK tersebut**. Gunakan hanya bila asesor menilai kesesuaiannya.

| MK | Bukti pendukung | Cakupan yang jujur |
|---|---|---|
| Probabilitas dan Statistika (STI241093, 3 SKS) | `scripts/eval_stats.py`, `tests/test_eval_stats.py`, `docs/PENELITIAN.md` Bab 3–4: penyajian data, ukuran pemusatan/sebaran (mean, median, SD, persentil), interval kepercayaan (Wilson, bootstrap), uji hipotesis (McNemar), regresi logistik di `src/onprem_ai/nlp/train.py` | Kuat pada statistik deskriptif, inferensi proporsi/berpasangan, dan regresi logistik untuk klasifikasi; belum mencakup regresi linear/multivariat penuh atau deret waktu. Jangan mengklaim cakupan penuh tanpa bukti tambahan. |
| Kecerdasan Artifisial (A16 di Matriks v3) | Pipeline RAG hybrid, gerbang answerability, klasifikasi TF-IDF + regresi logistik, evaluasi kuantitatif | Bukti penggunaan dan evaluasi teknik AI lokal; bukan pengembangan model bahasa dari nol |

---

## 6. Berkas yang perlu disertakan saat pengumpulan RPL

- [ ] Tautan repo publik `onprem-ai` (branch/PR bukti upgrade) dan/atau salinan PDF laporan penelitian.
- [ ] `docs/PENELITIAN.md` (atau PDF hasil render) dan `docs/PROPOSAL_PENELITIAN.md`.
- [ ] `docs/RPL_PORTFOLIO.md` (dokumen ini).
- [ ] Tangkapan layar keluaran `python scripts\eval_stats.py`, `eval_classification.py`, `eval_retrieval_benchmark.py`, dan `pytest` (tanpa data pribadi/rahasia).
- [ ] Form resmi yang diminta PMB (F02, F03a, F03b bila relevan, F06) — isi mengacu pada dokumen ini dan Matriks Evaluasi Diri v3/v4, bukan menggantikannya.
- [ ] Pastikan tidak ada `.env`, token, kunci API, atau data pribadi (NIK/KK/alamat) yang ikut diunggah ke repo/Drive publik.

---

## 7. Batas klaim

Portofolio ini **tidak** mengklaim:

- performa produksi atau kesiapan deploy;
- bahwa sistem mencapai akurasi 100% pada data baru (justru dev 100% vs held-out 84,6% dilaporkan sebagai risiko overfitting);
- bahwa pipeline klasifikasi lebih unggul dari baseline (McNemar p = 0,581);
- bahwa latensi in-process mewakili latensi end-to-end API;
- bahwa laporan ini telah dipresentasikan dalam seminar resmi kampus (naskah proposal disiapkan untuk mempertahankan keputusan metodologis saat asesmen).
