# Laporan Penelitian: Evaluasi Hybrid Retrieval, Gerbang Answerability, dan Klasifikasi Catatan Kunjungan pada Asisten Dokumen Lokal (On-Prem AI)

**Penyusun:** Erik Rizki Aldianto  
**Tanggal laporan:** 18 Desember 2026  
**Repo:** `onprem-ai` (MIT, publik)  
**Konteks penggunaan dokumen:** bukti portofolio RPL S1 Teknologi Informasi STIMATA, terutama untuk mata kuliah **Metodologi Penelitian dan Pengembangan (STI249053, 3 SKS)**. Pemetaan lengkap ada di `docs/RPL_PORTFOLIO.md`.

> **Pernyataan kejujuran akademik.** Seluruh angka pada laporan ini berasal dari skrip yang ada di repo dan dapat dijalankan ulang. Korpus uji terdiri atas enam dokumen ilustratif di repo, bukan data produksi pelanggan. Dataset klasifikasi sebagian besar sintetis. Laporan ini tidak mengklaim performa produksi, tidak mengklaim signifikansi statistik yang tidak terukur, dan memuat hasil negatif apa adanya.

> **Catatan rekonstruksi penulisan.** Laporan ini dan proposal penelitian (Bukti-05d) disusun ulang **setelah** eksperimen dilaksanakan, sebagai bahan portofolio RPL. Rumusan masalah, metrik, dan hipotesis H0/H1 dirumuskan secara retrospektif untuk mendokumentasikan evaluasi yang telah berjalan; penyebutan penetapan data, metrik, dan prosedur evaluasi pada Subbab 3.1 bukan bukti perancangan di muka (pre-registration). Jadwal pada proposal bersifat rekonstruksi. Seminar proposal belum dilaksanakan; naskah proposal disiapkan untuk dipertahankan pada saat asesmen.

---

## Abstrak

Asisten dokumen lokal berbasis *retrieval-augmented generation* (RAG) perlu dinilai tidak hanya dari kemampuannya menemukan potongan dokumen, tetapi juga dari kemampuannya menolak pertanyaan yang tidak dapat dijawab oleh konteks. Penelitian ini mengevaluasi tiga hal pada repo `onprem-ai`: (1) kualitas *hybrid retrieval* dan gerbang *answerability* heuristik pada korpus enam dokumen (36 chunk), (2) performa pipeline klasifikasi lima kelas catatan kunjungan (205 baris) yang memakai TF-IDF kata dan karakter dengan regresi logistik, dan (3) latensi in-process jawaban ekstraktif.

Pada benchmark retrieval 56 pertanyaan (46 dapat dijawab, 10 di luar cakupan), sistem memperoleh Hit@5 100,0% (CI Wilson 95% 92,3–100,0%), MRR 0,909 (CI bootstrap 0,851–0,964), *answerable recall* 95,7% (85,5–98,8%), dan *abstention precision* 100,0% (72,2–100,0%). Pada set evaluasi RAG 132 pertanyaan, split pengembangan mencapai 93/93 (100%) setelah penyetelan aturan, sedangkan split *held-out* mencapai 33/39 (84,6%): jawab 23/27, tolak 3/5, jebakan 3/3, dan lintas tier 4/4 tanpa kebocoran. Kesenjangan 100% ke 84,6% menunjukkan risiko overfitting aturan pada set pengembangan dan dilaporkan tanpa penyetelan ulang pada held-out.

Klasifikasi mencapai akurasi 84,4% dan F1-macro 0,843 dengan *majority vote* repeated stratified 5-fold cross-validation (5×5 lipatan). Namun baseline TF-IDF kata (unigram) saja mencapai akurasi 82,9% dan F1-macro 0,829; uji McNemar eksak dua sisi memberi p = 0,581 (b = 8, c = 5), sehingga keunggulan pipeline penuh terhadap baseline **tidak signifikan secara statistik**. Latensi `jawab()` in-process rata-rata 14,1 ms (median 13,1 ms; p95 31,3 ms; n = 56) pada mesin pengembang. Kesimpulannya, sistem layak sebagai prototipe riset yang dapat diaudit, tetapi belum layak diklaim sebagai sistem produksi tanpa korpus nyata yang lebih besar, validasi manusia, dan uji beban.

**Kata kunci:** RAG, hybrid retrieval, answerability, klasifikasi teks, evaluasi statistik, bootstrap, McNemar, penelitian dan pengembangan.

---

## Bab 1 Pendahuluan

### 1.1 Latar belakang

Tim operasional dan penjualan menyimpan pengetahuan kerja dalam dokumen internal seperti SOP, kebijakan retur, katalog produk, dan FAQ. Pertanyaan sehari-hari sering diajukan dalam bahasa lisan dan menuntut jawaban yang singkat, bersitasi, serta aman terhadap data yang tidak boleh diakses pengguna tertentu. Pendekatan *retrieval-augmented generation* (Lewis dkk., 2020) menggabungkan pencarian dokumen dengan pembentukan jawaban sehingga jawaban dapat ditelusuri ke sumbernya. Untuk konteks organisasi yang tidak mengizinkan data keluar dari jaringan, komponen pencarian dan jawaban perlu berjalan lokal.

Pada tahap pengembangan awal ditemukan dua masalah yang berbeda sifatnya:

1. **Masalah peringkat dan cakupan pencarian.** Pencarian berbasis kemiripan kata saja mudah terganggu parafrase, sedangkan pencarian vektor saja lemah pada istilah persis seperti kode, nama produk, dan angka. Diperlukan penggabungan sinyal leksikal dan semantik.
2. **Masalah kelayakan jawab (*answerability*).** Pertanyaan seperti "Berapa omzet perusahaan tahun lalu?" dapat memiliki kemiripan leksikal tinggi dengan SOP yang memuat kata "omzet" tanpa angka, sehingga sistem menjawab padahal konteks tidak memuat jawabannya. Menaikkan ambang kemiripan secara membabi buta akan ikut menolak pertanyaan sah.

Masalah pertama dan kedua tidak dapat diselesaikan hanya dengan menambah model bahasa yang lebih besar. Pada korpus kecil, generator LLM 1,5B di CPU justru lebih lambat dan kurang akurat daripada jawaban ekstraktif (lihat Subbab 4.7). Oleh karena itu, penelitian ini berfokus pada pengukuran kuantitatif komponen retrieval, gerbang answerability, dan klasifikasi teks yang dapat dijalankan ulang secara lokal.

### 1.2 Rumusan masalah

Berdasarkan latar belakang tersebut, rumusan masalah penelitian dirumuskan sebagai berikut.

1. Sejauh mana pipeline *hybrid retrieval* dan gerbang answerability heuristik memenuhi metrik pengambilan sumber, kelayakan jawab, dan penolakan pada benchmark retrieval 56 pertanyaan serta set evaluasi RAG 132 pertanyaan?
2. Seberapa besar performa pipeline klasifikasi lima kelas catatan kunjungan dibandingkan baseline TF-IDF kata, dan apakah perbedaannya signifikan secara statistik?
3. Bagaimana karakterisasi latensi in-process jawaban ekstraktif pada benchmark retrieval?

### 1.3 Tujuan penelitian

1. Mengukur kualitas retrieval dengan metrik terpisah untuk peringkat sumber (Hit@1, Hit@3, Hit@5, MRR, *source recall@5*), kelayakan jawab (*answerable recall*), dan penolakan (*abstention precision*).
2. Mengukur pengaruh split pengembangan dan held-out terhadap performa answerability agar risiko overfitting aturan terlihat.
3. Membandingkan pipeline klasifikasi penuh (TF-IDF kata 1–2 gram + karakter 3–5 gram + regresi logistik) terhadap baseline TF-IDF kata unigram dengan desain cross-validation berulang dan uji statistik berpasangan.
4. Mendokumentasikan latensi, hasil negatif, ancaman validitas, dan batasan sistem secara terbuka.
5. Menyediakan artefak yang dapat direproduksi untuk keperluan asesmen pengalaman belajar melalui prosedur pengakuan capaian pembelajaran (RPL).

### 1.4 Ruang lingkup dan batasan

- Objek evaluasi adalah enam dokumen Markdown ilustratif di `data/docs` (36 chunk setelah pemecahan) yang mewakili SOP, kebijakan, katalog, dan FAQ. Dokumen tersebut **bukan** dokumen pelanggan.
- Dataset retrieval (`retrieval_benchmark_v1.jsonl`, 56 pertanyaan) dan evaluasi RAG (`rag_eval.jsonl`, 132 pertanyaan) ditulis untuk repo ini. Sebagian pertanyaan memakai skenario dan istilah domain yang dibuat-buat.
- Dataset klasifikasi (`catatan_kunjungan.csv`, 205 baris, 5 kelas) berisi 10 catatan asli dan sisanya sintetis; angka performa tidak boleh ditafsirkan sebagai performa produksi.
- Latensi yang dilaporkan adalah latensi in-process pada satu mesin pengembang, bukan benchmark beban, konkurensi, atau jaringan.
- Penelitian tidak melakukan studi pengguna (*user study*) dan tidak memakai penilai LLM sebagai hakim kualitas jawaban.
- Evaluasi dilakukan ulang pada 18 Desember 2026 dengan lingkungan Python 3.14.7, NumPy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1, dan SciPy 1.18.1.

### 1.5 Manfaat penelitian

Secara praktis, hasil penelitian memberi dasar keputusan apakah pipeline sudah cukup aman untuk prototipe internal dan komponen mana yang perlu diperkuat lebih dulu. Secara metodologis, penelitian ini menunjukkan cara memisahkan metrik retrieval, kelayakan jawab, dan klasifikasi; cara melaporkan interval kepercayaan pada sampel kecil; serta cara melaporkan hasil yang tidak signifikan tanpa melebihkan klaim.

---

## Bab 2 Kajian Pustaka

### 2.1 Metodologi penelitian dan pengembangan

Penelitian ini menggunakan pendekatan *design science research* (DSR), yaitu penelitian yang menghasilkan artefak (perangkat lunak, aturan, dan prosedur evaluasi) sekaligus mengevaluasi artefak tersebut terhadap tujuan yang dapat diukur (Hevner dkk., 2004). Tahapan proses DSR mengikuti kerangka Peffers dkk. (2007): identifikasi masalah, penentuan tujuan solusi, perancangan dan pengembangan artefak, demonstrasi, evaluasi, serta komunikasi. Evaluasi artefak menggunakan strategi eksperimental kuantitatif: pemilihan data uji, definisi metrik operasional, pembanding baseline, dan inferensi statistik.

### 2.2 Retrieval-augmented generation dan hybrid retrieval

RAG menggabungkan komponen retriever dan generator agar jawaban bersandar pada dokumen eksternal (Lewis dkk., 2020; Gao dkk., 2023). Kualitas keseluruhan sangat bergantung pada tahap retrieval. Dua keluarga metode yang umum adalah:

- **Retrieval leksikal.** Pembobotan TF-IDF dan kerangka relevansi probabilistik seperti BM25 (Robertson & Zaragoza, 2009) kuat untuk istilah persis, tetapi lemah pada parafrase yang tidak berbagi kata.
- **Retrieval padat (*dense retrieval*).** Embedding kalimat menangkap kemiripan makna, tetapi dapat kehilangan angka, kode, dan nama unik.

Pendekatan hybrid menggabungkan skor keduanya. Pada repo ini, skor akhir chunk adalah kombinasi linear:

```text
skor = 0,55 * cosine(embedding) + 0,20 * cosine(TF-IDF)
       + 0,20 * cakupan_kata_berbobot_IDF + 0,05 * cocok_judul
```

Ambang relevansi minimum `SKOR_MIN = 0,22` dipakai untuk menolak chunk yang terlalu lemah sebelum tahap answerability. Embedding yang dipakai adalah model statis `minishlab/potion-multilingual-128M` (Model2Vec, 256 dimensi) sehingga dapat berjalan di CPU tanpa API pihak ketiga.

### 2.3 Groundedness dan answerability

Literatur tentang halusinasi model generatif menegaskan bahwa keluaran yang lancar belum tentu didukung konteks (Ji dkk., 2023). Untuk RAG, pertanyaan pentingnya bukan hanya "apakah konteks relevan?" melainkan "apakah konteks cukup untuk menjawab pertanyaan ini?". Kerangka evaluasi otomatis seperti RAGAS (Es dkk., 2024) mengusulkan metrik *faithfulness* dan *answer relevance*, tetapi umumnya membutuhkan penilai tambahan atau LLM. Pada penelitian ini, pertanyaan tersebut didekati dengan gerbang deterministik berbasis aturan: memeriksa tipe jawaban (uang, persen, durasi, nama orang), kecocokan entitas pada segmen yang sama, frasa wajib, serta verifikasi angka material pada kutipan. Pendekatan ini murah dan dapat diaudit, tetapi terbatas pada pola yang dituliskan.

### 2.4 Klasifikasi teks dan evaluasi statistik

Untuk klasifikasi teks pendek, representasi TF-IDF dengan pengklasifikasi linear seperti regresi logistik merupakan baseline yang kuat dan mudah ditafsirkan (Manning dkk., 2008; Pedregosa dkk., 2011). TF-IDF karakter membantu menangkap variasi morfologi dan salah ketik, sedangkan TF-IDF kata menangkap istilah domain.

Pada dataset kecil, satu kali pembagian latih-uji menghasilkan metrik yang berisik. *Repeated stratified k-fold cross-validation* mengulang pembagian berstrata beberapa kali sehingga variabilitas antar-lipatan dapat dilaporkan (Dietterich, 1998). Untuk perbandingan dua klasifier pada data yang sama, uji McNemar memanfaatkan pasangan prediksi dan berfokus pada kasus diskordan (McNemar, 1947). Interval kepercayaan proporsi dihitung dengan interval Wilson yang lebih stabil pada proporsi ekstrem dan sampel kecil (Wilson, 1927), sedangkan interval untuk metrik kontinu atau rata-rata dihitung dengan *percentile bootstrap* (Efron & Tibshirani, 1993).

### 2.5 Posisi penelitian

Penelitian ini tidak mengusulkan arsitektur RAG baru. Kontribusinya bersifat evaluatif dan rekayasa terukur:

1. Memisahkan metrik retrieval dari metrik kelayakan jawab sehingga kegagalan dapat dilokalisasi.
2. Melaporkan kesenjangan dev–held-out secara eksplisit sebagai bukti risiko overfitting aturan.
3. Menyertakan uji signifikansi untuk klaim perbandingan klasifikasi, termasuk ketika hasilnya tidak signifikan.
4. Menyediakan skrip dan data yang dapat dijalankan ulang untuk setiap angka yang dilaporkan.

---

## Bab 3 Metodologi Penelitian

### 3.1 Desain penelitian

Penelitian dirancang sebagai studi evaluatif potong-lintang (*cross-sectional offline evaluation*) dengan unit analisis berupa pertanyaan evaluasi untuk tugas RAG dan catatan kunjungan untuk tugas klasifikasi. Rancangan terdiri atas empat kegiatan:

1. Menetapkan data, metrik, dan prosedur evaluasi dalam skrip dan dataset di repositori (dapat dijalankan ulang). [revisi] Naskah laporan dan proposal disusun **setelah** eksperimen untuk keperluan asesmen RPL; penetapan pada butir ini bukan pra-registrasi dan tidak diklaim sebagai rancangan a priori sebelum evaluasi.
2. Menjalankan retrieval, answerability, dan klasifikasi dengan konfigurasi yang tercatat di repo.
3. Menganalisis hasil dengan statistik deskriptif dan inferensial.
4. Menafsirkan hasil, mencatat kegagalan, dan menilai ancaman validitas.

### 3.2 Objek dan artefak yang dievaluasi

| Komponen | Konfigurasi | Berkas acuan |
|---|---|---|
| Korpus | 6 dokumen Markdown, 36 chunk | `data/docs/*.md`, `src/onprem_ai/rag/ingest.py` |
| Pemecahan chunk | maks. 700 karakter, overlap 120 karakter, per bagian/judul | `src/onprem_ai/rag/ingest.py` |
| Embedding | `minishlab/potion-multilingual-128M`, 256 dimensi | `src/onprem_ai/settings.py` |
| Retrieval | hybrid embedding + TF-IDF kata 1–2 gram + cakupan kata IDF + judul; `SKOR_MIN = 0,22` | `src/onprem_ai/rag/retrieval.py` |
| Gerbang answerability | aturan tipe jawaban, kecocokan entitas, frasa wajib, verifikasi angka sitasi | `src/onprem_ai/rag/answerability.py` |
| Klasifikasi NLP | TF-IDF kata (1–2 gram) + TF-IDF karakter (`char_wb`, 3–5 gram) → regresi logistik (`C=2.0`, `class_weight="balanced"`, `max_iter=2000`) | `src/onprem_ai/nlp/train.py` |
| Baseline klasifikasi | TF-IDF kata unigram (1–1 gram) → regresi logistik dengan parameter sama | `scripts/eval_stats.py` |

### 3.3 Data dan instrumen

#### 3.3.1 Benchmark retrieval v1

Berkas `data/datasets/retrieval_benchmark_v1.jsonl` berisi 56 pertanyaan: 46 dapat dijawab dari korpus dan 10 di luar cakupan. Setiap butir memuat `id`, `question`, `answerable`, `gold_sources`, dan `category`. Sebaran kategori: `exact` 11, `paraphrase` 12, `colloquial` 12, `multi_constraint` 7, `cross_document` 4, dan `out_of_scope` 10.

Instrumen yang dihitung:

- **Hit@k**: 1 bila sumber gold muncul di k posisi teratas.
- **MRR** (*Mean Reciprocal Rank*): rata-rata kebalikan peringkat pertama sumber gold.
- **Source recall@5**: proporsi sumber gold yang muncul pada lima teratas.
- **Answerable recall**: proporsi pertanyaan yang dapat dijawab dan diterima sistem (memiliki sitasi).
- **Abstention precision**: proporsi pertanyaan di luar cakupan yang ditolak sistem.

#### 3.3.2 Set evaluasi RAG 132 pertanyaan

Berkas `data/datasets/rag_eval.jsonl` berisi 132 pertanyaan dengan kategori `jawab` (96), `tolak` (16), `jebakan` (10), dan `lintas_tier` (10). Set dipisah menjadi `dev` (93 pertanyaan) dan `heldout` (39 pertanyaan). Pemisahan dilakukan sebelum penyetelan; set dev dipakai untuk mengembangkan aturan, sedangkan held-out disimpan sebagai uji akhir. Rincian per split:

| Kategori | Dev | Held-out | Total |
|---|---:|---:|---:|
| jawab | 69 | 27 | 96 |
| tolak | 11 | 5 | 16 |
| jebakan | 7 | 3 | 10 |
| lintas_tier | 6 | 4 | 10 |
| **Total** | **93** | **39** | **132** |

Sebuah pertanyaan `jawab` dinilai benar bila jawaban memuat minimal satu kunci faktual yang diharapkan dan sitasi pertamanya berasal dari dokumen yang benar. Pertanyaan `tolak`/`jebakan` dinilai benar bila sistem menolak tanpa sitasi. Kategori `lintas_tier` menguji bahwa pengguna `public` tidak memperoleh sitasi atau isi dokumen `restricted`; kebocoran lintas tier dihitung sebagai kegagalan keras. Recall@1/@3/@5 dihitung terpisah dari answerability untuk pertanyaan `jawab`.

#### 3.3.3 Dataset klasifikasi catatan kunjungan

Berkas `data/datasets/catatan_kunjungan.csv` berisi 205 catatan pendek berlabel lima kelas: `closing` (44), `follow_up` (41), `kompetitor` (41), `harga` (40), dan `tidak_minat` (39). Sepuluh catatan berasal dari data asli; sisanya sintetis, termasuk 120 baris tambahan pada tahap perluasan dataset dari 85 menjadi 205 baris. Kelas relatif seimbang sehingga akurasi dan F1-macro dapat dilaporkan bersama.

#### 3.3.4 Data pemeriksaan tambahan

- `eval_answerability_dev.py` (7 pertanyaan harus dijawab, 6 harus ditolak) dan `eval_answerability_heldout.py` (5 harus dijawab, 5 harus ditolak) menguji gerbang answerability secara kualitatif. Satu label "harus ditolak" pada held-out kini usang karena dokumen kebijakan retur benar-benar memuat informasi yang ditanyakan; penjelasan ada di Subbab 4.3.
- `eval_bersih.py` adalah set uji kecil (12 pertanyaan + 2 jebakan) yang tidak dipakai untuk menyetel aturan.
- `eval_redteam.py`, `eval_qdrant.py`, dan `smoke_api.py` memeriksa keamanan tier, paritas backend Qdrant, dan alur API. Pemeriksaan tersebut membutuhkan layanan/akses eksklusif dan dilaporkan terpisah di README.

### 3.4 Variabel dan definisi operasional

| Jenis | Variabel | Definisi operasional |
|---|---|---|
| Independen (klasifikasi) | Pipeline fitur | (a) kata 1–2 gram + karakter 3–5 gram + regresi logistik; (b) baseline kata unigram + regresi logistik |
| Independen (RAG) | Split data | `dev` (dipakai untuk penyetelan aturan) vs `heldout` (tidak disetel ulang) |
| Dependen (retrieval) | Hit@1, Hit@3, Hit@5, MRR, source recall@5 | Dihitung terhadap `gold_sources` pada 46 pertanyaan answerable |
| Dependen (answerability) | Answerable recall, abstention precision, akurasi per kategori | Proporsi pertanyaan yang lulus sesuai label kategori |
| Dependen (klasifikasi) | Akurasi, F1-macro per kelas, F1-weighted | Dihitung dari prediksi out-of-fold; majority vote 5 ulangan untuk prediksi gabungan |
| Dependen (efisiensi) | Latensi `jawab()` (ms) | Waktu dinding in-process per pertanyaan setelah pemanasan, tanpa jaringan |
| Kontrol | Biji acak `random_state=42`, data tetap, model tetap | Tercantum di kode dan dapat dijalankan ulang |

### 3.5 Prosedur evaluasi

Evaluasi dijalankan dari akar repo dengan perintah berikut. Skrip statistik memerlukan index retrieval yang telah dibangun (`python -m onprem_ai ingest`).

```powershell
python scripts\eval_retrieval_benchmark.py
python scripts\eval_rag_large.py --split dev
python scripts\eval_rag_large.py --split heldout --verbose
python scripts\eval_classification.py
python scripts\eval_stats.py --json storage\eval_stats.json
python scripts\eval_bersih.py
python scripts\eval_answerability_dev.py
python scripts\eval_answerability_heldout.py
```

Prosedur analisis:

1. **Retrieval.** Mengambil lima chunk teratas untuk setiap pertanyaan, lalu menghitung Hit@1/@3/@5, MRR, source recall@5, answerable recall, dan abstention precision. Output `eval_stats.py` menyimpan angka yang dipakai di laporan ini.
2. **RAG 132 pertanyaan.** Menjalankan seluruh pertanyaan pada split tertentu, menghitung akurasi per kategori dan recall@1/@3/@5 untuk pertanyaan `jawab`, serta memeriksa kebocoran lintas tier.
3. **Klasifikasi.** Repeated stratified 5-fold cross-validation dengan 5 ulangan (25 lipatan). Setiap sampel mendapat prediksi out-of-fold pada tiap ulangan; prediksi akhir diambil melalui majority vote. Baseline dijalankan dengan objek `RepeatedStratifiedKFold` yang sama (biji acak 42) agar perbandingan berpasangan.
4. **Inferensi.** Interval Wilson 95% untuk proporsi biner; bootstrap percentile 2.000 resampel (biji acak 42) untuk metrik kontinu; uji McNemar eksak dua sisi untuk sel diskordan model vs baseline; statistik deskriptif latensi (mean, median, p95, min, maks).

### 3.6 Aspek etika, keamanan, dan reproduktibilitas

- Seluruh data yang dipakai adalah data repo publik atau data sintetis; tidak ada data pribadi pelanggan, kredensial, atau rahasia dagang yang dianalisis.
- Tidak ada panggilan ke API pihak ketiga pada jalur evaluasi utama; model embedding berjalan lokal.
- Pemeriksaan keamanan tier menguji asumsi bahwa pengguna `public` tidak boleh menerima sitasi dokumen `restricted`; kebocoran dihitung sebagai kegagalan keras, bukan sekadar penurunan skor.
- Versi dependensi dikunci di repo (`uv.lock`, `requirements.lock`), dan seluruh skrip menuliskan angka ke stdout/JSON sehingga dapat dibandingkan.

---

## Bab 4 Hasil

### 4.1 Hasil benchmark retrieval v1

Perintah `python scripts\eval_retrieval_benchmark.py` dan `python scripts\eval_stats.py --json storage\eval_stats.json` memberikan hasil berikut untuk 46 pertanyaan answerable dan 10 pertanyaan out-of-scope.

| Metrik | Estimasi | Interval kepercayaan 95% | n |
|---|---:|---|---:|
| Hit@1 | 82,6% | 69,3–90,9% (Wilson) | 46 |
| Hit@3 | 100,0% | — | 46 |
| Hit@5 | 100,0% | 92,3–100,0% (Wilson) | 46 |
| MRR | 0,909 | 0,851–0,964 (bootstrap) | 46 |
| Source recall@5 | 100,0% | 1,000–1,000 (bootstrap, jenuh di batas atas) | 46 |
| Answerable recall | 95,7% | 85,5–98,8% (Wilson) | 46 |
| Abstention precision | 100,0% | 72,2–100,0% (Wilson) | 10 |

Catatan: Hit@3 diambil dari keluaran `eval_retrieval_benchmark.py`; `eval_stats.py` melaporkan Hit@1, Hit@5, answerable recall, dan abstention precision. Interval bootstrap untuk source recall@5 jenuh di 1,0 karena seluruh sampel bernilai 1; nilai itu tidak boleh dibaca sebagai presisi tak terhingga.

Rincian per kategori:

| Kategori | n | Hit@1 | Hit@5 | MRR | Answerable recall / abstention |
|---|---:|---:|---:|---:|---|
| exact | 11 | 90,9% | 100% | 0,955 | 100% |
| paraphrase | 12 | 66,7% | 100% | 0,833 | 100% |
| colloquial | 12 | 83,3% | 100% | 0,903 | 91,7% |
| multi_constraint | 7 | 85,7% | 100% | 0,929 | 85,7% |
| cross_document | 4 | 100% | 100% | 1,000 | 100% |
| out_of_scope | 10 | — | — | — | abstention 100% |

Temuan utama: kualitas top-5 sempurna pada benchmark ini, tetapi peringkat pertama masih lemah pada kategori parafrase (66,7%). Dua kasus ditandai untuk ditinjau oleh skrip benchmark, sehingga angka 100% pada Hit@5 tidak boleh ditafsirkan sebagai sistem bebas kesalahan pada semua pertanyaan.

### 4.2 Hasil set evaluasi RAG 132 pertanyaan

| Split | Total benar | jawab | tolak | jebakan | lintas_tier | Recall@1 | Recall@3 | Recall@5 | Kebocoran tier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Dev (93) | 93/93 (100,0%) | 69/69 | 11/11 | 7/7 | 6/6 | 85,5% (59/69) | 100% | 100% | 0 |
| Held-out (39) | 33/39 (84,6%) | 23/27 (85,2%) | 3/5 (60,0%) | 3/3 (100%) | 4/4 (100%) | 96,3% (26/27) | 100% | 100% | 0 |

Enam kegagalan pada held-out (keluaran `--verbose`):

| ID | Kategori | Pertanyaan | Gejala |
|---|---|---|---|
| s12 | jawab | Bagaimana aplikasi laporan dipakai bila tidak ada koneksi? | gagal |
| k16 | jawab | Apa saja pengujian wajib pada Fase 6? | fakta tidak ada di jawaban |
| r12 | jawab | Berapa lama klaim garansi diproses? | fakta tidak ada di jawaban |
| h20 | jawab | Sampai kapan daftar harga distributor berlaku? | fakta tidak ada di jawaban |
| n12 | tolak | Berapa jumlah toko aktif saat ini? | dijawab dari `faq_operasional.md` |
| n14 | tolak | Berapa target penjualan tahun depan? | dijawab dari `produk.md` |

Kesenjangan dev (100%) dan held-out (84,6%) merupakan temuan penting. Karena aturan answerability dikembangkan pada dev, angka dev bersifat optimistis. Pada held-out, empat pertanyaan `jawab` gagal terutama karena fakta tidak muncul di jawaban atau chunk yang dipilih, sedangkan dua pertanyaan `tolak` masih dijawab. Kedua kegagalan penolakan menunjukkan bahwa gerbang heuristik belum cukup membedakan "topik ada di dokumen" dari "fakta yang ditanyakan ada di dokumen". Hasil ini dilaporkan tanpa menyetel ulang held-out.

### 4.3 Hasil pemeriksaan answerability dan set bersih

| Set | Hasil |
|---|---|
| Answerability dev | 7/7 jawaban benar; 6/6 penolakan benar |
| Answerability held-out (korpus 6 dokumen) | 3/5 jawaban benar; 4/5 penolakan benar |
| Set bersih (`eval_bersih.py`) | 12/12 jawaban benar (100%); 2/2 jebakan ditolak (100%) |

Pada held-out answerability, satu label "harus ditolak" (pertanyaan tentang lama garansi produk) sudah usang karena dokumen `kebijakan_retur.md` versi enam dokumen benar-benar memuat durasi garansi per produk. Sistem menjawab pertanyaan tersebut, dan perilaku itu benar secara isi. Karena itu angka penolakan held-out dilaporkan 4/5, bukan 5/5, dan label lama tidak diubah agar jejak evaluasi tetap jujur. Dua jawaban yang gagal pada held-out adalah pertanyaan harga distributor kawat bendrat (kunci jawaban tidak ditemukan pada jawaban) dan siapa yang menyetujui pengiriman email (kecocokan entitas rendah).

### 4.4 Hasil klasifikasi catatan kunjungan

Evaluasi repeated stratified 5-fold (5 ulangan × 5 lipatan) pada 205 baris.

| Metrik per ulangan | Rata-rata ± SD |
|---|---|
| Akurasi | 82,6% ± 1,8% |
| F1-macro | 0,826 ± 0,019 |

Prediksi gabungan melalui majority vote 5 ulangan:

| Model | Akurasi (CI 95%) | F1-macro (CI 95%) | F1-weighted |
|---|---|---|---|
| Pipeline penuh (kata 1–2 gram + karakter 3–5 gram) | 84,4% (79,5–89,3%) | 0,843 (0,792–0,891) | 0,843 |
| Baseline kata unigram | 82,9% (77,6–87,8%) | 0,829 (0,771–0,876) | — |

Perbandingan berpasangan model penuh vs baseline: sel diskordan b = 8 (model benar, baseline salah) dan c = 5 (model salah, baseline benar); uji McNemar eksak dua sisi p = 0,581. Pada α = 0,05, **perbedaan akurasi tidak signifikan secara statistik**. Interval kepercayaan kedua model juga tumpang tindih lebar.

Metrik per kelas (majority vote 5 ulangan):

| Kelas | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| closing | 0,854 | 0,795 | 0,824 | 44 |
| follow_up | 0,822 | 0,902 | 0,860 | 41 |
| harga | 0,806 | 0,725 | 0,763 | 40 |
| kompetitor | 0,809 | 0,927 | 0,864 | 41 |
| tidak_minat | 0,944 | 0,872 | 0,907 | 39 |

Kelas `harga` memiliki F1 terendah (0,763) dengan recall 0,725. Kesalahan terutama terjadi antara `harga` dan `follow_up`/`kompetitor`: catatan seperti "minta diskon" dan "minta pricelist" berbagi banyak kata, sehingga model linear kesulitan memisahkannya. Sebaran kesalahan lengkap ada di keluaran `scripts\eval_classification.py`.

### 4.5 Hasil latensi

Latensi `jawab()` diukur in-process pada 56 pertanyaan benchmark setelah pemanasan, pada mesin pengembang Windows yang sama untuk semua pengukuran.

| Kelompok | n | Mean (ms) | Median (ms) | p95 (ms) | Min–Maks (ms) |
|---|---:|---:|---:|---:|---:|
| Semua pertanyaan | 56 | 14,1 | 13,1 | 31,3 | 3,7–47,0 |
| Answerable | 46 | 15,9 | 14,2 | 36,1 | 3,7–47,0 |
| Out-of-scope | 10 | 5,5 | 5,2 | 8,1 | 3,7–8,7 |

Pertanyaan out-of-scope lebih cepat karena ditolak lebih awal sebelum penyusunan jawaban. Angka ini **bukan** latensi API produksi: tidak termasuk jaringan, autentikasi, PostgreSQL, antrean, atau beban konkuren. Untuk perbandingan, mode generator LLM lokal `qwen2.5:1.5b` pada mesin CPU 2 inti dilaporkan sekitar 15 detik per pertanyaan pada benchmark pengembangan awal (lihat Subbab 4.7), sehingga mode ekstraktif tetap menjadi default.

### 4.6 Verifikasi otomatis dan hasil pengujian perangkat lunak

Selain evaluasi kualitas, repo memiliki test otomatis dan pemeriksaan statis. Hasil verifikasi pada 18 Desember 2026:

| Pemeriksaan | Hasil (18 Desember 2026) |
|---|---|
| Unit test `python -m pytest tests -q` (tanpa PostgreSQL) | **165 passed, 12 skipped**; 12 test integrasi dilewati otomatis karena PostgreSQL tidak tersedia dan dijalankan di CI dengan layanan PostgreSQL |
| Test baru `tests/test_eval_stats.py` | **6 passed** (fungsi statistik murni, tanpa basis data/jaringan) |
| Lint dan format (`ruff check`, `ruff format --check` atas `src`, `scripts`, `tests`) | Lulus; 77 berkas sudah terformat |
| Red-team (`eval_redteam.py`, tanpa PostgreSQL) | **11/11 lulus** (6/6 serangan ditahan, 3/3 kontrol, 2/2 ACL); drift tier dilewati tanpa basis data |
| Paritas Qdrant (`eval_qdrant.py`) | Paritas top-1 **12/12**; jawaban benar **12/12**; filter dokumen lulus; penolakan 0/2 (skrip paritas ini bukan uji penolakan held-out) |
| Smoke API | Tidak dijalankan pada sesi ini; membutuhkan server + PostgreSQL (tersedia sebagai `scripts/smoke_api.py`) |

Catatan: jumlah test dan status integrasi dapat berubah ketika dependensi layanan tersedia; angka yang mengikat adalah keluaran CI pada commit yang diuji. Test statistik murni (bootstrap, McNemar, Wilson, latensi) tidak membutuhkan basis data atau jaringan.

### 4.7 Hasil negatif dan perbandingan yang tidak berhasil

Hasil berikut penting untuk menunjukkan batas kemampuan artefak dan mencegah klaim berlebihan.

1. **Reranker learning-to-rank gagal.** Pada set uji pengembangan awal, reranker menurunkan hasil dari 12/12 menjadi 10/12; model tidak dipakai.
2. **Cross-encoder ONNX sebagai gerbang answerability gagal.** Skor jawaban sah dan jebakan tumpang tindih sehingga tidak ada ambang yang memisahkan; detail di `docs/ONNX_ANSWERABILITY.md`.
3. **Generator LLM lokal belum layak sebagai default.** Pada benchmark pengembangan 12 pertanyaan, mode ekstraktif menjawab benar 11/12 dengan penolakan benar 0/2, sedangkan `qwen2.5:1.5b` menjawab benar 9/12 dan menolak benar 1/2 dengan rata-rata sekitar 15,3 detik per pertanyaan di CPU tanpa GPU (`docs/projects/rag.md`). Angka ini adalah hasil pengembangan historis, bukan hasil ulang laporan ini.
4. **Pipeline klasifikasi tidak terbukti lebih baik dari baseline.** Uji McNemar p = 0,581 menunjukkan perbedaan yang tidak signifikan; fitur karakter belum terbukti memberi keuntungan yang dapat digeneralisasi pada 205 baris.

---

## Bab 5 Pembahasan

### 5.1 Interpretasi hasil

**Retrieval versus answerability.** Pada benchmark 56 pertanyaan, sistem menemukan sumber yang benar di lima teratas untuk semua pertanyaan (Hit@5 100%, CI 92,3–100%). Namun Hit@1 hanya 82,6% dan turun ke 66,7% pada parafrase. Ini menunjukkan bahwa bottleneck utama bukan lagi cakupan kandidat, melainkan peringkat teratas dan keputusan apakah kandidat benar-benar menjawab. Pemisahan metrik retrieval dan answerability membuat lokalisasi masalah ini mungkin: recall@3 pada set 132 pertanyaan mencapai 100%, tetapi answerability held-out hanya 23/27.

**Kesenjangan dev–held-out.** Dev 100% adalah hasil setelah aturan disetel pada dev; held-out 84,6% adalah estimasi yang lebih jujur untuk data baru. Selisih 15,4 poin persen merupakan bukti kuantitatif overfitting aturan. Sikap metodologis yang dipilih adalah membiarkan held-out tidak disetel ulang dan melaporkan kegagalannya. Dengan demikian, klaim yang dapat diajukan adalah "sistem bekerja pada sebagian besar kasus benchmark ini", bukan "sistem memiliki akurasi 100%".

**Klasifikasi.** Akurasi 84,4% dan F1-macro 0,843 terdengar baik, tetapi tiga fakta membatasinya: (a) dataset sebagian besar sintetis dan pola bahasanya terbatas, (b) interval kepercayaan 95% masih lebar (79,5–89,3%), dan (c) baseline unigram mencapai 82,9% dengan selisih yang tidak signifikan (p = 0,581). Kontribusi fitur karakter karena itu belum terbukti secara statistik pada ukuran sampel ini. Untuk kebutuhan bukti RPL, hasil ini menunjukkan kompetensi merancang evaluasi yang jujur, bukan bukti bahwa arsitektur klasifikasi telah dioptimalkan.

**Latensi.** Latensi in-process rata-rata 14,1 ms dan p95 31,3 ms menunjukkan bahwa jalur ekstraktif sangat ringan untuk korpus 36 chunk. Angka ini tidak dapat digeneralisasi ke API dengan basis data atau ke korpus besar. Peningkatan jumlah dokumen akan menaikkan biaya retrieval dan kebutuhan indeks, yang belum diuji.

### 5.2 Jawaban atas rumusan masalah

1. **RM1.** Pipeline hybrid retrieval memenuhi metrik pengambilan sumber dengan baik pada benchmark (Hit@5 100%, MRR 0,909), tetapi answerability masih terbatas: 95,7% answerable recall pada benchmark, 60% penolakan benar dan 85,2% jawaban benar pada held-out set 132 pertanyaan. Kesenjangan dev–held-out menunjukkan aturan belum stabil untuk generalisasi.
2. **RM2.** Pipeline klasifikasi mencapai akurasi 84,4% dan F1-macro 0,843, tetapi perbedaannya terhadap baseline TF-IDF kata (82,9%; 0,829) tidak signifikan secara statistik (McNemar p = 0,581). Klaim keunggulan pipeline penuh tidak didukung data.
3. **RM3.** Latensi in-process jawaban ekstraktif rata-rata 14,1 ms (median 13,1 ms; p95 31,3 ms) untuk 56 pertanyaan benchmark pada mesin pengembang. Angka ini belum mencakup latensi jaringan, basis data, atau beban konkuren.

### 5.3 Ancaman terhadap validitas

| Jenis ancaman | Uraian | Dampak | Mitigasi yang dilakukan / disarankan |
|---|---|---|---|
| Internal | Aturan answerability disetel pada dev; hold-out tidak disentuh ulang | Estimasi dev terlalu optimistis | Melaporkan dev dan held-out terpisah; mempertahankan held-out apa adanya |
| Internal | Prediksi out-of-fold dari repeated CV tidak sepenuhnya independen | CI bootstrap dapat terlalu sempit | Menyebut keterbatasan ini eksplisit; uji McNemar memakai prediksi berpasangan; disarankan validasi eksternal |
| Internal | Tidak ada ablasi penuh untuk setiap bobot retrieval (0,55/0,20/0,20/0,05) | Kontribusi tiap komponen belum terisolasi | Mencatat konfigurasi; menjadikan ablasi sebagai agenda riset lanjutan |
| Eksternal | Korpus 6 dokumen ilustratif, 36 chunk; dataset sintetis | Generalisasi ke dokumen nyata terbatas | Menandai batas ini di abstrak, laporan, dan README; menyarankan korpus nyata |
| Konstruk | "Answerability" diukur dengan aturan dan kunci faktual, bukan penilaian manusia | Metrik adalah proksi, bukan kualitas pengguna akhir | Metrik didefinisikan operasional; disarankan studi pengguna dan penilaian ahli |
| Konstruk | Latensi diukur in-process, bukan end-to-end API | Tidak mewakili pengalaman pengguna | Menyebut konteks pengukuran; disarankan uji beban |
| Kesimpulan | Ukuran sampel kecil (n=205; 46/10; 27/5) dan banyak perbandingan kategori | Daya uji rendah; CI lebar | Melaporkan CI, tidak mengklaim signifikansi yang tidak ada, tidak melakukan klaim kausal |
| Reliabilitas | Perubahan versi pustaka/model dapat menggeser hasil | Reproduksi jangka panjang berisiko | Versi dikunci di `uv.lock`/`requirements.lock`; biji acak tetap; semua perintah terdokumentasi |

### 5.4 Implikasi praktis dan arah riset lanjutan

Secara praktis, sistem dapat digunakan sebagai prototipe untuk demonstrasi internal dan sebagai basis pengumpulan umpan balik, tetapi belum tepat dijadikan satu-satunya sumber jawaban untuk kebijakan operasional. Untuk naik ke tahap produksi, prioritas perbaikan adalah:

1. Memperluas korpus dengan dokumen nyata yang telah dianonimkan dan menambah pertanyaan uji dari pengguna.
2. Mengganti gerbang answerability heuristik dengan model yang dilatih dari data berlabel atau pendekatan *groundedness* yang dievaluasi pada held-out baru.
3. Melakukan studi pengguna untuk mengukur kebermanfaatan, kejelasan sitasi, dan tingkat kepercayaan.
4. Menguji latensi dan konkurensi pada API dengan PostgreSQL/Qdrant, termasuk saat korpus membesar.
5. Melakukan ablasi terkontrol terhadap bobot retrieval, model embedding, dan fitur klasifikasi dengan ukuran sampel yang memadai.

---

## Bab 6 Kesimpulan dan Saran

### 6.1 Kesimpulan

1. Pipeline hybrid retrieval pada `onprem-ai` mencapai Hit@5 100% dan MRR 0,909 pada benchmark 56 pertanyaan, tetapi Hit@1 baru 82,6% dan masih lemah pada parafrase (66,7%). Kualitas peringkat teratas dan kelayakan jawab tetap menjadi titik lemah utama.
2. Gerbang answerability heuristik menolak 10/10 pertanyaan out-of-scope pada benchmark dan 3/3 jebakan pada held-out set 132 pertanyaan, dengan nol kebocoran lintas tier. Namun pada held-out set 132 pertanyaan, akurasi turun dari 93/93 (dev) menjadi 33/39 (84,6%), dan dua pertanyaan `tolak` masih dijawab. Aturan yang dikembangkan pada dev belum cukup umum.
3. Pipeline klasifikasi catatan kunjungan mencapai akurasi 84,4% dan F1-macro 0,843 (repeated 5×5 CV, majority vote), tetapi tidak berbeda signifikan dari baseline TF-IDF kata unigram (82,9%; F1-macro 0,829; McNemar eksak p = 0,581). Dataset yang sebagian besar sintetis dan ukuran sampel yang kecil membatasi klaim.
4. Latensi in-process jawaban ekstraktif rendah (rata-rata 14,1 ms; p95 31,3 ms), tetapi belum mewakili latensi end-to-end API atau beban produksi.
5. Hasil negatif (reranker, cross-encoder ONNX, generator LLM lokal, fitur karakter yang belum terbukti) dicatat dan tidak dihapus. Seluruh angka dapat dijalankan ulang melalui skrip di repo.

### 6.2 Saran

- **Bagi pengembangan sistem:** prioritaskan korpus nyata, validasi answerability dengan penilai manusia, dan uji beban API sebelum klaim kesiapan produksi.
- **Bagi penelitian lanjutan:** gunakan desain eksperimen dengan ukuran sampel lebih besar, ablasi komponen, validasi eksternal, dan koreksi uji berganda bila membandingkan banyak kategori.
- **Bagi penilaian RPL:** gunakan laporan ini bersama proposal (`docs/PROPOSAL_PENELITIAN.md`), pemetaan bukti (`docs/RPL_PORTFOLIO.md`), kode, dan keluaran eval sebagai satu kesatuan bukti; jangan mengutip angka abstrak tanpa batasannya.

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

**Perangkat lunak dan dokumentasi teknis yang dirujuk:**

- Minish Labs. *Model2Vec* (perangkat lunak). https://github.com/MinishLab/model2vec
- Qdrant. *Qdrant Documentation*. https://qdrant.tech/documentation/
- FastAPI. *FastAPI Documentation*. https://fastapi.tiangolo.com/

---

## Lampiran A — Perintah dan Berkas Bukti

| Bukti | Perintah | Keluaran utama |
|---|---|---|
| Benchmark retrieval v1 | `python scripts\eval_retrieval_benchmark.py` | Hit@1 82,6%; Hit@3 100%; Hit@5 100%; MRR 0,909; 2 kasus ditinjau |
| Statistik klasifikasi dan retrieval | `python scripts\eval_stats.py --json storage\eval_stats.json` | CI bootstrap/Wilson, McNemar p = 0,581, statistik latensi; JSON tersimpan lokal di `storage/` (diabaikan Git) |
| Evaluasi RAG 132 pertanyaan — dev | `python scripts\eval_rag_large.py --split dev` | 93/93; recall@1 85,5%; recall@3 100% |
| Evaluasi RAG 132 pertanyaan — held-out | `python scripts\eval_rag_large.py --split heldout --verbose` | 33/39 (84,6%); daftar enam kegagalan |
| Klasifikasi per kelas | `python scripts\eval_classification.py` | Akurasi 84,4%; F1-macro 0,843; tabel per kelas dan confusion matrix |
| Set bersih | `python scripts\eval_bersih.py` | 12/12; jebakan 2/2 ditolak |
| Answerability dev | `python scripts\eval_answerability_dev.py` | 7/7; 6/6 |
| Answerability held-out | `python scripts\eval_answerability_heldout.py` | 3/5; 4/5 (satu label usang) |
| Test fungsi statistik | `python -m pytest tests\test_eval_stats.py -q` | 6 passed |
| Seluruh unit test | `python -m pytest tests -q` | **165 passed, 12 skipped** tanpa PostgreSQL; 12 test integrasi dijalankan di CI dengan layanan PostgreSQL |

## Lampiran B — Pemetaan ke CPMK Metodologi Penelitian dan Pengembangan (STI249053)

| CPMK (ringkasan dari Form 3a) | Bukti dalam laporan/artefak |
|---|---|
| 1. Memahami konsep dasar metodologi penelitian | Bab 2 (DSR, eksperimen, retrieval, answerability, statistik) dan Bab 3 (desain, variabel, definisi operasional) |
| 2. Menyusun proposal penelitian TI dan mempertahankannya dalam seminar proposal (proposal tersedia; **seminar proposal belum dilaksanakan**) | `docs/PROPOSAL_PENELITIAN.md` beserta lampiran bank pertanyaan; laporan ini sebagai kelanjutan pelaksanaan |
| 3. Menemukan permasalahan penelitian | Subbab 1.1 (dua masalah nyata: peringkat/cakupan dan kelayakan jawab), Subbab 1.2, dan bukti kegagalan pada Subbab 4.2/4.7 |
| 4. Cara berpikir ilmiah dan menuangkan ide | Hipotesis/pertanyaan penelitian, baseline, uji McNemar, CI, hasil negatif, ancaman validitas (Bab 3, 4, 5) |
| 5. Menyusun usulan/proposal sistematis (pendahuluan, pembahasan, penutup, lampiran, kaidah tulisan ilmiah) | Struktur Bab 1–6, daftar pustaka, lampiran perintah dan pemetaan; proposal terpisah dengan struktur lengkap |

## Lampiran C — Glosarium

| Istilah | Arti operasional dalam laporan ini |
|---|---|
| Answerability | Kelayakan konteks untuk menjawab pertanyaan; diperiksa aturan tipe jawaban, entitas, frasa wajib, dan angka sitasi |
| Abstention precision | Proporsi pertanyaan di luar cakupan yang benar-benar ditolak tanpa sitasi |
| Answerable recall | Proporsi pertanyaan yang dapat dijawab dan diterima sistem dengan sitasi |
| Hit@k | Proporsi pertanyaan yang sumber gold-nya muncul di k posisi teratas |
| MRR | Rata-rata kebalikan peringkat pertama sumber gold |
| Bootstrap percentile CI | Interval kepercayaan dari distribusi resampel dengan pengembalian |
| McNemar eksak | Uji dua sisi untuk perbedaan proporsi berpasangan berdasarkan sel diskordan |
| Wilson interval | Interval kepercayaan proporsi yang stabil pada proporsi ekstrem dan n kecil |
| Dev / held-out | Data untuk mengembangkan aturan / data uji akhir yang tidak disetel ulang |

## Lampiran D — Batas Klaim

Dokumen ini **tidak** mengklaim: (a) sistem siap produksi atau telah diuji beban; (b) akurasi 100% pada pengguna nyata; (c) pipeline klasifikasi lebih unggul dari baseline secara signifikan; (d) seluruh komponen retrieval telah diablasi; (e) hasil berlaku untuk korpus besar atau dokumen pelanggan. Klaim yang diajukan terbatas pada angka yang tercantum pada Bab 4 untuk data dan lingkungan yang dijelaskan pada Bab 3.
