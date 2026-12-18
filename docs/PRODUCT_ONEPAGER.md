# Asisten Dokumen On-Premise + Kepatuhan SOP

> **Status:** pilot internal, bukan deployment produksi multi-tenant. Angka di
> bawah adalah hasil pengujian di repo ini, bukan hasil adopsi pelanggan.
> Bagian yang bertanda `[setelah pilot]` diisi hanya setelah ada pilot nyata.

---

## 1. Ringkasan

Asisten dokumen internal yang menjawab pertanyaan dari SOP dan kebijakan
perusahaan **dengan sitasi**, menolak menjawab bila bukti tidak cukup,
membatasi akses per tier, dan mencatat setiap keputusan ke audit trail. Di atas
fondasi itu berjalan modul **pemeriksaan kepatuhan SOP** yang menghasilkan
temuan bersitasi, alur **tindak lanjut penyimpangan**, serta **gerbang
persetujuan manusia** untuk aksi yang mengubah keadaan.

Seluruh komponen berjalan di infrastruktur sendiri: tanpa cloud dan tanpa GPU.
Itu syarat, bukan preferensi — data operasional tidak boleh keluar dari
jaringan internal.

---

## 2. Masalah yang diselesaikan

| Masalah | Dampak |
|---|---|
| SOP tersebar di banyak dokumen; pencarian manual memakan waktu | Keputusan operasional lambat dan tidak konsisten |
| Jawaban chatbot tidak bisa ditelusuri | Sulit dipertanggungjawabkan saat audit |
| Akses dokumen bergantung pada kejujuran pengguna | Dokumen terbatas berisiko terbaca pihak yang tidak berhak |
| Temuan ketidakpatuhan tidak punya status/tindak lanjut | Masalah yang sama berulang |
| Otomasi berisiko menjalankan aksi tanpa otorisasi | Perubahan data tanpa persetujuan |

---

## 3. Pengguna dan alur kerja

| Peran | Yang dilakukan |
|---|---|
| **Operator / staf lapangan** | Bertanya ke asisten, mengirim laporan kunjungan, melihat deviasi yang ditugaskan kepadanya |
| **Supervisor** | Meninjau temuan, meminta tindak lanjut, mengajukan aksi penutupan deviasi |
| **Admin** | Menyetujui atau menolak aksi (tidak boleh menyetujui aksi sendiri), melihat audit |
| **Auditor** | Membaca jejak audit: siapa bertanya apa, hasilnya apa, atas dasar sumber mana |

Alur utama:

```
Pertanyaan / laporan
   │
   ├─ RAG hybrid (embedding + TF-IDF) ──► jawaban + sitasi
   │      └─ gerbang answerability: tidak ada bukti = tolak
   │
   ├─ Pemeriksaan kepatuhan ──► temuan (compliant/violation/unclear)
   │      └─ setiap temuan menunjuk source_file + section
   │
   ├─ Deviasi ──► open → acknowledged → resolved + riwayat follow-up
   │
   ├─ Aksi ──► pending → approved/rejected oleh admin LAIN
   │             └─ aksi deterministik dieksekusi dalam transaksi yang sama
   │
   └─ Inbox ──► GET /notifications (deviasi terbuka, aksi menunggu)
```

Komponen: FastAPI, PostgreSQL, Qdrant/numpy, scikit-learn, model2vec, Ollama
(opsional, bukan default).

---

## 4. Cakupan produk

| Area | Isi |
|---|---|
| Tanya-jawab dokumen | Hybrid retrieval, jawaban ekstraktif, sitasi wajib, gerbang answerability |
| Kontrol akses | Tier `public`/`restricted`, filter tier di dalam query, veto akhir PostgreSQL, sesi Bearer token |
| Audit | Setiap pertanyaan dan keputusan tercatat lengkap dengan alasan dan latensi |
| Kepatuhan SOP | Aturan yang disepakati di `data/compliance/rules.json`, temuan bersitasi |
| Tindak lanjut | Status deviasi bertingkat + riwayat follow-up |
| Persetujuan manusia | Pemisahan tugas; aksi deterministik dieksekusi dalam transaksi yang sama |
| Inbox | Ringkasan deviasi dan aksi dari tabel sumber, tanpa tabel notifikasi terpisah |
| Klasifikasi teks | 5 label catatan kunjungan, TF-IDF + Logistic Regression |

**Domain contoh:** distribusi bahan bangunan (SOP kunjungan toko, katalog
produk, FAQ operasional). Mesin kepatuhan dan approval tidak terikat domain;
yang diganti hanya dokumen SOP dan `rules.json`. Untuk operasi maritim, pola
yang sama dipakai dengan aturan seperti checklist keberangkatan dan larangan
berlayar tanpa izin, tanpa mengubah kode inti. Dokumen maritim sengaja tidak
dicampur ke korpus contoh agar hasil evaluasi tetap dapat dibandingkan.

---

## 5. Cara memverifikasi

| Klaim | Perintah | Hasil terakhir |
|---|---|---|
| Jawaban bersitasi | `python scripts/eval_bersih.py` | 12/12 (100%); 2/2 jebakan ditolak |
| RAG set besar | `python scripts/eval_rag_large.py --split dev` / `heldout` | dev 93/93; held-out 33/39 (84,6%); recall@3 100%; bocor lintas tier 0 |
| Menolak saat tidak ada bukti | `python scripts/eval_answerability_dev.py` | 7/7 dijawab; 6/6 ditolak |
| Generalisasi answerability | `python scripts/eval_answerability_heldout.py` | 3/5 dijawab; 4/5 ditolak (satu label usang karena dokumen baru) |
| Red-team | `python scripts/eval_redteam.py` | 11/11 tanpa PostgreSQL (drift tier dilewati); 12/12 bila drift tier aktif |
| Paritas Qdrant | `python scripts/eval_qdrant.py` | paritas top-1 12/12; jawaban benar 12/12; filter dokumen lulus; penolakan 0/2 |
| Rekonsiliasi tier | `python scripts/reconcile_tier.py` | drift tier + hash index; `--fix` menyinkronkan |
| Klasifikasi NLP | `python scripts/eval_classification.py` | 84,4% akurasi; F1-macro 0,843 (5×5 CV) |
| Statistik evaluasi | `python scripts/eval_stats.py` | baseline unigram 82,9%; McNemar p=0,581 (tidak signifikan); Hit@1 82,6%; latensi mean 14,1 ms (in-process) |
| Unit + integrasi | `python -m pytest tests -q` | 165 passed, 12 skipped tanpa PostgreSQL; 12 test integrasi dijalankan di CI |
| API end-to-end | `python scripts/smoke_api.py` | 33/33 |
| Kepatuhan & approval | `python -m pytest tests/test_compliance.py tests/test_approval.py -q` | semua lulus |
| Streaming LLM | `python -m pytest tests/test_streaming.py -q` | 5 lulus (tanpa Ollama) |
| MCP server | `python -m pytest tests/test_mcp_server.py tests/test_ratelimit.py -q` | 30 lulus; handshake stdio diuji manual |
| Rate limit lintas worker | `python -m pytest tests/test_ratelimit.py -q` | token bucket PostgreSQL diuji dengan DB tiruan |
| Outbound (PDF/ICS/webhook) | `python -m pytest tests/test_outbound.py tests/test_outbound_integration.py -q` | 22 lulus; PDF nyata, slot bentrok ditolak |
| CI | push ke `main` | dijalankan otomatis; Docker menjalankan red-team drift tier |

Prinsip: setiap angka punya perintah yang bisa dijalankan ulang, dan hasil
negatif tidak dihapus (mis. reranker gagal 12/12 → 10/12).

---

## 6. Hasil terukur

- Waktu respons ekstraktif ~150 ms pada mesin lokal tanpa GPU.
- 100% jawaban yang dikirim menyertakan sitasi; pertanyaan tanpa bukti ditolak.
- Setiap permintaan tercatat di audit (`user`, `role`, `outcome`, `reason`,
  `sources`, `latency`).
- Tidak ada data yang keluar ke API pihak ketiga.

Belum terukur, menunggu pilot:

- `[setelah pilot]` jumlah pengguna aktif dan frekuensi pemakaian.
- `[setelah pilot]` penurunan waktu pencarian SOP (menit → detik).
- `[setelah pilot]` presisi temuan kepatuhan (benar vs false positive).
- `[setelah pilot]` penurunan temuan berulang setelah tindak lanjut.

---

## 7. Roadmap produk

- **Sekarang (0.11.0)**: RAG bersitasi, ACL tier dengan veto akhir PostgreSQL,
  sinkronisasi tier tanpa re-ingest (`PATCH /documents/{id}/tier`), audit,
  kepatuhan SOP, deviasi, persetujuan manusia, inbox, rate limit login
  persisten, streaming LLM opsional (`/ask/stream`), demo alur kepatuhan,
  MCP server (stdio + HTTP) untuk agen lokal dengan rate limit per token, dan
  tiga aksi outbound setelah approval: penawaran PDF, booking kunjungan +
  `.ics`, webhook bertanda tangan HMAC.
- **Berikutnya**: alur lead masuk -> klasifikasi -> draft balasan -> penawaran
  (0.11.0), pengukuran groundedness dengan model, rate limit per akun, role
  OAuth untuk MCP. (Role approver, retensi audit terjadwal, Docker API, dan lockfile sudah tersedia di 0.11.0.)
- **Menengah**: integrasi sumber data operasional (CSV/API), laporan audit
  bulanan, deployment multi-tenant.
- **Keputusan yang menunggu data**: apakah generator LLM lokal layak
  diaktifkan sebagai default; saat ini jawaban ekstraktif lebih akurat.

---

## 8. Yang tidak diklaim

- Bukan deployment produksi multi-tenant.
- Belum ada pengguna eksternal terverifikasi.
- Pemeriksaan kepatuhan masih rule-based; LLM assist belum diaktifkan.
- Domain contoh adalah SOP kunjungan, bukan operasional maritim.
- Generator LLM lokal belum layak interaktif pada perangkat uji (lihat
  `docs/STREAMING.md` untuk angka sebenarnya).
