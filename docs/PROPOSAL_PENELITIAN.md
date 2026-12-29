# Proposal Penelitian

## Evaluasi Hybrid Retrieval, Gerbang Answerability, dan Klasifikasi Catatan Kunjungan pada Asisten Dokumen Lokal (On-Prem AI)

**Penyusun:** Erik Rizki Aldianto  
**Program studi:** S1 Teknologi Informasi STIMATA (pengajuan RPL)  
**Mata kuliah yang dituju:** Metodologi Penelitian dan Pengembangan (STI249053, 3 SKS)  
**Status naskah:** Usulan penelitian yang disusun untuk keperluan asesmen RPL; **bukan** bukti bahwa seminar proposal telah dilaksanakan. Naskah ini disusun **setelah** eksperimen dijalankan (dokumentasi retrospektif untuk asesmen RPL), bukan rancangan yang ditetapkan sebelum evaluasi.  
**Repo pendukung:** `onprem-ai` (MIT, publik)  
**Tanggal:** 18 Desember 2026

> Naskah ini adalah versi usulan dari penelitian yang laporannya tersedia di `docs/PENELITIAN.md`. Karena penelitian sudah dijalankan sebagai artefak perangkat lunak, usulan ini berfungsi ganda: (1) merekonstruksi perumusan masalah dan rancangan yang mendasari evaluasi yang telah dijalankan, dan (2) menyiapkan bahan untuk mempertahankan keputusan metodologis saat asesmen.
>
> **Catatan rekonstruksi penulisan.** Naskah usulan ini disusun **setelah** eksperimen dijalankan untuk keperluan asesmen RPL. Rumusan masalah dan rancangan direkonstruksi dari pekerjaan yang telah berjalan; jadwal bersifat rekonstruksi; seminar proposal belum dilaksanakan. Angka hasil tidak dimasukkan ke dalam usulan ini kecuali sebagai motivasi awal.

---

## 1. Latar Belakang

Pengetahuan operasional tim penjualan dan operasional tersebar dalam dokumen internal: SOP kunjungan, kebijakan retur, katalog produk, harga distributor, kebijakan keamanan, dan FAQ. Mencari jawaban secara manual membutuhkan waktu, dan jawaban yang diambil dari konteks dokumen berisiko salah kutip bila sistem tidak menyertakan sumber.

*Retrieval-augmented generation* (RAG) menawarkan pendekatan untuk menjawab pertanyaan dari dokumen internal dengan sitasi (Lewis dkk., 2020). Namun, pada korpus kecil dan sumber daya lokal, terdapat dua persoalan yang saling terkait tetapi berbeda:

1. **Persoalan peringkat dan cakupan retrieval.** Pencarian leksikal kuat pada istilah persis, sedangkan pencarian vektor kuat pada parafrase. Penggabungan keduanya (hybrid retrieval) diharapkan menutup kelemahan masing-masing.
2. **Persoalan kelayakan jawab (*answerability*).** Pertanyaan yang topiknya disebut di dokumen belum tentu dapat dijawab oleh dokumen tersebut. Sistem yang hanya mengandalkan ambang kemiripan cenderung menjawab pertanyaan di luar cakupan, sementara menaikkan ambang akan menolak pertanyaan sah.

Pengembangan awal di repo `onprem-ai` menunjukkan bahwa menambah model bahasa yang lebih besar bukan solusi otomatis: pada CPU tanpa GPU, generator LLM lokal 1,5B lebih lambat dan kurang akurat dibanding jawaban ekstraktif. Oleh karena itu, penelitian ini memusatkan perhatian pada pengukuran komponen retrieval, gerbang answerability, dan klasifikasi catatan kunjungan secara terpisah, dengan data dan skrip yang dapat diaudit.

---

## 2. Rumusan Masalah dan Pertanyaan Penelitian

### 2.1 Rumusan masalah

1. Sejauh mana pipeline hybrid retrieval dan gerbang answerability heuristik pada `onprem-ai` memenuhi metrik pengambilan sumber, kelayakan jawab, dan penolakan pada benchmark retrieval 56 pertanyaan serta set evaluasi RAG 132 pertanyaan?
2. Seberapa besar performa pipeline klasifikasi lima kelas catatan kunjungan dibandingkan baseline TF-IDF kata, dan apakah perbedaannya signifikan secara statistik?
3. Bagaimana karakterisasi latensi in-process jawaban ekstraktif pada benchmark retrieval?

### 2.2 Pertanyaan penelitian dan hipotesis

| Kode | Pertanyaan / hipotesis | Jenis analisis |
|---|---|---|
| RP1 | Berapa Hit@1, Hit@3, Hit@5, MRR, source recall@5, answerable recall, dan abstention precision pada benchmark retrieval 56 pertanyaan? | Deskriptif + interval kepercayaan |
| RP2 | Berapa akurasi per kategori dan recall@1/@3/@5 pada set RAG 132 pertanyaan untuk split dev dan held-out? Apakah terjadi kebocoran lintas tier? | Deskriptif + pemeriksaan kegagalan keras |
| RP3 | Berapa akurasi dan F1-macro pipeline klasifikasi penuh serta baseline kata unigram pada repeated stratified 5-fold CV? | Deskriptif + CI bootstrap |
| H0 | Tidak ada perbedaan akurasi antara pipeline penuh dan baseline kata unigram pada prediksi out-of-fold yang berpasangan. | Uji McNemar eksak dua sisi, α = 0,05 |
| H1 | Terdapat perbedaan akurasi antara pipeline penuh dan baseline kata unigram. | Uji McNemar eksak dua sisi, α = 0,05 |
| RP4 | Bagaimana distribusi latensi `jawab()` in-process (mean, median, p95, min, maks)? | Statistik deskriptif |

Hipotesis diuji hanya untuk perbandingan klasifikasi yang datanya berpasangan. Untuk RP1, RP2, dan RP4 tidak diajukan klaim signifikansi inferensial karena desainnya deskriptif-evaluatif; interval kepercayaan dilaporkan untuk menunjukkan ketidakpastian.

---

## 3. Tujuan, Manfaat, dan Ruang Lingkup

### 3.1 Tujuan

1. Mengukur kualitas retrieval secara terpisah dari kualitas answerability.
2. Membandingkan performa pipeline klasifikasi dengan baseline secara berpasangan dan melaporkan signifikansinya apa adanya.
3. Mengukur latensi in-process jalur jawaban ekstraktif.
4. Mendokumentasikan batasan, hasil negatif, dan ancaman validitas.
5. Menghasilkan artefak skrip dan data yang dapat direproduksi.

### 3.2 Manfaat

- **Praktis:** memberi dasar apakah prototipe layak dipakai untuk demonstrasi internal dan komponen mana yang perlu diperbaiki sebelum produksi.
- **Metodologis:** memberi contoh evaluasi jujur pada sampel kecil dengan pemisahan metrik, interval kepercayaan, baseline, dan pelaporan hasil tidak signifikan.
- **Akademik/RPL:** menunjukkan penerapan siklus metodologi penelitian dan pengembangan dari rumusan masalah, proposal, eksperimen, analisis, hingga pelaporan.

### 3.3 Ruang lingkup dan batasan

- Objek: enam dokumen Markdown ilustratif (36 chunk) dan dataset evaluasi di repo `onprem-ai`.
- Dataset: benchmark retrieval 56 pertanyaan, set RAG 132 pertanyaan (dev 93, held-out 39), dan 205 catatan kunjungan berlabel lima kelas.
- Tidak mencakup: studi pengguna, penilaian ahli manusia, uji beban API, korpus dokumen nyata pelanggan, atau perbandingan dengan LLM sebagai hakim.
- Hasil tidak dimaksudkan untuk generalisasi ke luar konteks repo ini.

---

## 4. Kajian Pustaka Singkat

1. **Design science research.** Penelitian pengembangan artefak perangkat lunak dievaluasi terhadap tujuan yang terukur dan dikomunikasikan bersama batasannya (Hevner dkk., 2004; Peffers dkk., 2007). Penelitian ini mengikuti alur identifikasi masalah, perancangan artefak, evaluasi, dan komunikasi.
2. **RAG dan hybrid retrieval.** RAG menggabungkan retriever dan generator (Lewis dkk., 2020; Gao dkk., 2023). Skor hybrid pada repo menggabungkan embedding statis, TF-IDF, cakupan kata berbobot IDF, dan kecocokan judul. TF-IDF dan kerangka relevansi probabilistik (Robertson & Zaragoza, 2009) menjadi rujukan untuk sinyal leksikal.
3. **Answerability dan groundedness.** Risiko jawaban tidak didukung konteks merupakan masalah yang terdokumentasi pada literatur halusinasi (Ji dkk., 2023). Evaluasi otomatis berbasis LLM seperti RAGAS (Es dkk., 2024) membutuhkan penilai tambahan. Penelitian ini memilih gerbang deterministik berbasis aturan agar dapat diaudit tanpa API eksternal, dengan konsekuensi keterbatasan generalisasi.
4. **Klasifikasi teks dan evaluasi.** TF-IDF dengan regresi logistik adalah baseline kuat untuk teks pendek (Manning dkk., 2008; Pedregosa dkk., 2011). Repeated stratified k-fold mengurangi risiko split yang kebetulan menguntungkan (Dietterich, 1998). Uji McNemar (1947), interval Wilson (1927), dan bootstrap (Efron & Tibshirani, 1993) digunakan untuk inferensi pada sampel kecil.

**Celah yang diisi.** Penelitian ini tidak menawarkan arsitektur baru. Celah yang diisi adalah kurangnya pelaporan evaluasi yang memisahkan retrieval, answerability, dan klasifikasi pada artefak lokal yang sama, disertai interval kepercayaan, baseline, uji signifikansi, dan hasil negatif yang dapat direproduksi.

---

## 5. Metodologi Penelitian

### 5.1 Desain

Studi evaluatif potong-lintang dengan pendekatan kuantitatif dan kerangka design science research. Unit analisis: pertanyaan evaluasi (tugas RAG) dan catatan kunjungan (tugas klasifikasi). Tidak ada intervensi terhadap manusia dan tidak ada pengumpulan data pribadi.

### 5.2 Sumber data

| Data | Ukuran | Sumber | Catatan kejujuran |
|---|---:|---|---|
| Korpus dokumen | 6 dokumen, 36 chunk | `data/docs/*.md` | Dokumen ilustratif repo |
| Benchmark retrieval v1 | 56 pertanyaan | `data/datasets/retrieval_benchmark_v1.jsonl` | 46 answerable, 10 out-of-scope; enam kategori |
| Set evaluasi RAG | 132 pertanyaan | `data/datasets/rag_eval.jsonl` | Split dev 93 dan held-out 39; kategori jawab/tolak/jebakan/lintas tier |
| Catatan kunjungan | 205 baris, 5 kelas | `data/datasets/catatan_kunjungan.csv` | 10 catatan asli, sisanya sintetis (120 tambahan dari 85 menjadi 205) |
| Set answerability dev/held-out | 7+6 dan 5+5 | `scripts/eval_answerability_*.py` | Satu label held-out usang karena korpus bertambah |
| Set bersih | 12 pertanyaan + 2 jebakan | `scripts/eval_bersih.py` | Tidak dipakai untuk menyetel aturan |

### 5.3 Variabel

- **Independen (klasifikasi):** jenis fitur pipeline (penuh vs baseline unigram).
- **Independen (RAG):** split data (dev vs held-out).
- **Dependen (retrieval):** Hit@1, Hit@3, Hit@5, MRR, source recall@5.
- **Dependen (answerability):** answerable recall, abstention precision, akurasi per kategori, kebocoran lintas tier.
- **Dependen (klasifikasi):** akurasi, F1-macro, F1-weighted, precision/recall/F1 per kelas.
- **Dependen (efisiensi):** latensi `jawab()` in-process dalam milidetik.
- **Kontrol:** data tetap, konfigurasi model tetap, `random_state=42`, lingkungan pustaka terkunci.

### 5.4 Prosedur pengumpulan dan analisis data

1. Bangun indeks retrieval lokal: `python -m onprem_ai ingest`.
2. Jalankan benchmark retrieval dan set RAG dengan skrip yang tercantum di Lampiran A.
3. Jalankan klasifikasi repeated stratified 5-fold (5 ulangan × 5 lipatan); ambil prediksi out-of-fold setiap ulangan dan bentuk prediksi majority vote.
4. Jalankan baseline unigram dengan lipatan dan biji acak yang sama.
5. Hitung interval Wilson 95% untuk proporsi, bootstrap percentile 2.000 resampel untuk metrik kontinu, uji McNemar eksak dua sisi untuk sel diskordan, dan statistik deskriptif latensi.
6. Simpan keluaran statistik ke JSON lokal (`storage/eval_stats.json`, diabaikan Git) dan catat angka di laporan.
7. Bandingkan hasil dev dan held-out tanpa menyetel ulang aturan pada held-out.

### 5.5 Rencana analisis statistik

- **Proporsi biner** (Hit@k, answerable recall, abstention precision): estimasi titik + interval Wilson 95%.
- **Metrik kontinu** (MRR, source recall@5) dan rata-rata: bootstrap percentile 95% dengan 2.000 resampel.
- **Perbandingan model berpasangan:** uji McNemar eksak dua sisi; tolak H0 bila p < 0,05. Laporkan b, c, dan p.
- **Deskriptif latensi:** mean, median, p95, min, maks; dilaporkan terpisah untuk semua pertanyaan, answerable, dan out-of-scope.
- **Tidak dilakukan:** koreksi uji berganda untuk kategori eksploratif, klaim kausal, atau pemodelan regresi multivariat.

### 5.6 Jadwal penelitian

| Minggu | Kegiatan | Luaran |
|---|---|---|
| 1 | Identifikasi masalah dan studi pustaka | Catatan masalah dan kerangka teori |
| 2 | Penetapan data, metrik, dan definisi operasional | Rancangan evaluasi |
| 3–4 | Pengembangan/pemeriksaan skrip evaluasi | Skrip retrieval, answerability, klasifikasi |
| 5 | Pengumpulan hasil dev dan pemeriksaan kegagalan | Tabel hasil dev |
| 6 | Pengujian held-out dan analisis statistik | Hasil held-out, CI, McNemar |
| 7 | Penulisan laporan, batasan, dan lampiran | Draf laporan penelitian |
| 8 | Pemeriksaan ulang angka dan presentasi | Laporan final dan bahan seminar |

Jadwal ini merupakan rekonstruksi tahapan pengembangan yang terdokumentasi di riwayat commit dan catatan repo; tanggal absolut tiap tahap tidak diklaim sebagai catatan penelitian formal.

### 5.7 Etika dan keamanan

- Tidak menggunakan data pribadi atau data pelanggan.
- Tidak mengirim data ke API pihak ketiga pada jalur evaluasi.
- Menguji kebocoran lintas tier sebagai kegagalan keras.
- Melaporkan keterbatasan dan hasil negatif.

### 5.8 Sumber daya

Penelitian menggunakan perangkat keras pengembang yang sudah ada dan pustaka open-source (Python, scikit-learn, NumPy, pandas, model embedding lokal). Tidak ada anggaran khusus yang diklaim.

---

## 6. Kontribusi dan Batasan yang Diharapkan

**Kontribusi:**

1. Protokol evaluasi terpisah untuk retrieval, answerability, dan klasifikasi pada asisten dokumen lokal.
2. Bukti kuantitatif mengenai kesenjangan dev–held-out pada aturan answerability.
3. Perbandingan berpasangan pipeline klasifikasi vs baseline dengan uji signifikansi.
4. Artefak yang dapat direproduksi (data, skrip, test, laporan).

**Batasan yang diakui:** korpus kecil dan ilustratif, dataset klasifikasi sebagian besar sintetis, tidak ada studi pengguna, tidak ada uji beban, dan tidak ada ablasi penuh seluruh komponen.

---

## 7. Rencana Luaran

| Luaran | Lokasi |
|---|---|
| Laporan penelitian | `docs/PENELITIAN.md` |
| Proposal penelitian | `docs/PROPOSAL_PENELITIAN.md` (dokumen ini) |
| Pemetaan bukti RPL | `docs/RPL_PORTFOLIO.md` |
| Skrip statistik | `scripts/eval_stats.py` |
| Test fungsi statistik | `tests/test_eval_stats.py` |
| Keluaran verifikasi | stdout skrip dan `storage/eval_stats.json` (lokal) |

---

## Daftar Pustaka

1. Dietterich, T. G. (1998). Approximate statistical tests for comparing supervised classification learning algorithms. *Neural Computation*, 10(7), 1895–1923.
2. Efron, B., & Tibshirani, R. J. (1993). *An Introduction to the Bootstrap*. Chapman & Hall/CRC.
3. Es, S., James, J., Espinosa-Anke, L., & Schockaert, S. (2024). RAGAS: Automated evaluation of retrieval augmented generation. *Proceedings of the 18th Conference of the European Chapter of the Association for Computational Linguistics: System Demonstrations*, 150–158.
4. Gao, Y., Xiong, Y., Gao, X., Jia, K., Pan, J., Bi, Y., Dai, Y., Sun, J., Wang, M., & Wang, H. (2023). Retrieval-augmented generation for large language models: A survey. *arXiv preprint arXiv:2312.10997*.
5. Hevner, A. R., March, S. T., Park, J., & Ram, S. (2004). Design science in information systems research. *MIS Quarterly*, 28(1), 75–105.
6. Ji, Z., Lee, N., Frieske, R., Yu, T., Su, D., Xu, Y., Ishii, E., Bang, Y. J., Madotto, A., & Fung, P. (2023). Survey of hallucination in natural language generation. *ACM Computing Surveys*, 55(12), Article 248.
7. Lewis, P., Perez, E., Piktus, A., Petroni, F., Karpukhin, V., Goyal, N., Küttler, H., Lewis, M., Yih, W., Rocktäschel, T., Riedel, S., & Kiela, D. (2020). Retrieval-augmented generation for knowledge-intensive NLP tasks. *Advances in Neural Information Processing Systems*, 33, 9459–9474.
8. Manning, C. D., Raghavan, P., & Schütze, H. (2008). *Introduction to Information Retrieval*. Cambridge University Press.
9. McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages. *Psychometrika*, 12(2), 153–157.
10. Pedregosa, F., Varoquaux, G., Gramfort, A., Michel, V., Thirion, B., Grisel, O., Blondel, M., Prettenhofer, P., Weiss, R., Dubourg, V., Vanderplas, J., Passos, A., Cournapeau, D., Brucher, M., Perrot, M., & Duchesnay, É. (2011). Scikit-learn: Machine learning in Python. *Journal of Machine Learning Research*, 12, 2825–2830.
11. Peffers, K., Tuunanen, T., Rothenberger, M. A., & Chatterjee, S. (2007). A design science research methodology for information systems research. *Journal of Management Information Systems*, 24(3), 45–77.
12. Robertson, S., & Zaragoza, H. (2009). The probabilistic relevance framework: BM25 and beyond. *Foundations and Trends in Information Retrieval*, 3(4), 333–389.
13. Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the American Statistical Association*, 22(158), 209–212.

---

## Lampiran A — Perintah Evaluasi yang Dijalankan

```powershell
python -m onprem_ai ingest
python scripts\eval_retrieval_benchmark.py
python scripts\eval_rag_large.py --split dev
python scripts\eval_rag_large.py --split heldout --verbose
python scripts\eval_classification.py
python scripts\eval_stats.py --json storage\eval_stats.json
python scripts\eval_bersih.py
python scripts\eval_answerability_dev.py
python scripts\eval_answerability_heldout.py
python -m pytest tests\test_eval_stats.py -q
```

## Lampiran B — Bahan Mempertahankan Proposal

Pertanyaan berikut sering diajukan penguji/asesor. Jawaban disiapkan berdasarkan keputusan metodologis di proposal dan batasan yang diakui.

| Pertanyaan | Poin jawaban |
|---|---|
| Mengapa memakai design science research, bukan eksperimen laboratorium murni? | Karena luaran utama adalah artefak perangkat lunak (sistem RAG lokal) yang harus dievaluasi terhadap tujuan praktis; DSR menyediakan kerangka iterasi masalah–artefak–evaluasi, sedangkan evaluasinya tetap kuantitatif dan memakai baseline. |
| Apa masalah penelitian yang spesifik? | Dua masalah terpisah: retrieval belum tentu menempatkan sumber yang benar di peringkat pertama, dan konteks yang relevan belum tentu cukup untuk menjawab (answerability). Keduanya butuh metrik dan perbaikan yang berbeda. |
| Mengapa tidak memakai LLM sebagai hakim kualitas jawaban? | Pada korpus kecil dan lingkungan lokal, LLM 1,5B di CPU lambat dan kurang akurat; penilaian LLM juga menambah variabilitas dan ketergantungan eksternal. Evaluasi ini memilih metrik deterministik yang dapat diaudit. |
| Mengapa korpusnya hanya enam dokumen? | Ini batas studi prototipe yang diakui. Tujuannya menunjukkan prosedur evaluasi dan lokalisasi kegagalan, bukan mengklaim generalisasi. Korpus nyata yang lebih besar adalah agenda lanjutan. |
| Mengapa memakai baseline TF-IDF unigram? | Untuk menguji apakah fitur tambahan (kata bigram dan karakter) benar-benar memberi nilai tambah. Baseline sederhana dan kuat mencegah klaim keunggulan yang tidak berdasar. |
| Apakah hasil klasifikasi signifikan? | Tidak. Uji McNemar eksak dua sisi memberi p = 0,581 (b = 8, c = 5), sehingga H0 tidak ditolak pada α = 0,05. Laporan menyatakan perbedaan tidak signifikan. |
| Apa arti kesenjangan dev 100% dan held-out 84,6%? | Indikasi overfitting aturan pada dev. Held-out tidak disetel ulang agar estimasi tetap jujur; kegagalan dianalisis satu per satu. |
| Apakah latensi 14 ms berarti sistem siap produksi? | Tidak. Itu latensi in-process pada satu mesin tanpa jaringan, autentikasi, basis data, atau konkurensi. Uji beban belum dilakukan. |
| Bagaimana etika data dijaga? | Data yang dipakai adalah data repo publik/sintetis; tidak ada data pribadi atau API eksternal; kebocoran lintas tier diuji sebagai kegagalan keras. |
| Apa kontribusi utama jika hasil sebagian negatif? | Kontribusi metodologis: pemisahan metrik, bukti risiko overfitting, uji berpasangan yang jujur, dan artefak yang dapat direproduksi. Hasil negatif tetap dilaporkan. |
