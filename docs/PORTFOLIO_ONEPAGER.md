# Portofolio — Asisten Dokumen On-Premise + Kepatuhan SOP

> **Status kejujuran:** ini proyek internal/pilot, bukan deployment produksi
> multi-tenant. Jangan klaim "sudah dipakai perusahaan" sebelum ada pilot nyata.
> Bagian yang bertanda `[isi setelah pilot]` disediakan untuk diisi dengan
> angka sebenarnya.

---

## 1. Ringkasan satu paragraf

Saya membangun asisten dokumen on-premise yang menjawab pertanyaan dari SOP dan
kebijakan internal **dengan sitasi**, menolak menjawab bila bukti tidak cukup,
membatasi akses per tier, dan mencatat setiap keputusan ke audit trail. Di atas
fondasi itu saya menambahkan modul **pemeriksaan kepatuhan SOP** yang
menghasilkan temuan bersitasi, alur **tindak lanjut penyimpangan**, serta
**gerbang persetujuan manusia** untuk aksi yang mengubah keadaan. Semua berjalan
tanpa cloud dan tanpa GPU — penting untuk data operasional yang tidak boleh
keluar dari jaringan internal.

---

## 2. Masalah yang diselesaikan

| Masalah | Dampak |
|---|---|
| SOP tersebar di banyak dokumen; pencarian manual memakan waktu | Keputusan operasional lambat dan tidak konsisten |
| Jawaban dari chatbot tidak bisa ditelusuri | Sulit dipertanggungjawabkan saat audit |
| Akses dokumen bergantung pada kejujuran pengguna | Dokumen terbatas berisiko terbaca pihak yang tidak berhak |
| Temuan ketidakpatuhan tidak punya status/tindak lanjut | Masalah yang sama berulang |
| Otomasi berisiko menjalankan aksi tanpa otorisasi | Perubahan data tanpa persetujuan |

---

## 3. Solusi

```
Laporan/pertanyaan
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
(opsional). Tidak ada dependensi ke API cloud.

**Catatan domain:** demo ini memakai kasus **distributor bahan bangunan**
(SOP kunjungan toko, katalog produk, FAQ operasional). Mesin kepatuhan dan
approval tidak terikat domain — yang diganti hanya dokumen SOP dan
`rules.json`. Untuk operasi maritim, pola yang sama dipakai dengan aturan
seperti checklist keberangkatan dan larangan berlayar tanpa izin, tanpa
mengubah kode inti. Saya sengaja tidak mencampur dokumen maritim ke corpus
demo agar hasil evaluasi tetap bisa dibandingkan.

---

## 4. Kontribusi pribadi

Saya mengerjakan seluruh siklus:

- **Desain & implementasi** skema PostgreSQL, modul RAG, ACL per tier, sesi
  Bearer token, audit trail, dan modul kepatuhan/approval.
- **Kebijakan keamanan**: tier diambil dari role sesi (bukan body request),
  fail-closed untuk dokumen tanpa metadata, filter tier di dalam query Qdrant,
  penjaga input dan redaksi keluaran.
- **Evaluasi**: set uji RAG, answerability, red-team, paritas Qdrant, smoke test
  API, dan unit/integration test.
- **Dokumentasi operasional**: instalasi, backup/restore, checklist rilis,
  batasan yang diketahui.

Yang bisa diverifikasi dari repo: riwayat commit, test, dan skrip evaluasi yang
bisa dijalankan ulang.

---

## 5. Cara pengujian

| Klaim | Cara uji | Hasil terakhir |
|---|---|---|
| Jawaban bersitasi | `python scripts/eval_bersih.py` | 11/12 (91,7%); 2/2 jebakan ditolak |
| Menolak saat tidak ada bukti | `python scripts/eval_answerability_dev.py` | 7/7 dijawab; 6/6 ditolak |
| Generalisasi answerability | `python scripts/eval_answerability_heldout.py` | 3/5 dijawab; 4/5 ditolak (dilaporkan apa adanya) |
| Red-team | `python scripts/eval_redteam.py` | 11/11 |
| Paritas Qdrant | `python scripts/eval_qdrant.py` | 12/12 |
| Unit + integrasi | `python -m pytest tests -q` | 63 lulus (6 integrasi di-skip tanpa DB) |
| API end-to-end | `python scripts/smoke_api.py` | 18/18 |
| Kepatuhan & approval | `python -m pytest tests/test_compliance.py tests/test_approval.py -q` | semua lulus |
| CI GitHub Actions | push ke `main` | 6/6 job hijau (unit 3 versi Python, integrasi PostgreSQL, gerbang RAG, docker) |

Prinsip pengujian: setiap angka punya perintah yang bisa dijalankan ulang, dan
hasil negatif tidak dihapus (mis. reranker gagal 12/12 → 10/12).

---

## 6. Hasil dan manfaat

Sudah terukur:

- Waktu respons ekstraktif ~150 ms pada mesin lokal tanpa GPU.
- 100% jawaban yang dikirim menyertakan sitasi; pertanyaan tanpa bukti ditolak.
- Setiap permintaan tercatat di audit (`user`, `role`, `outcome`, `reason`,
  `sources`, `latency`).
- Tidak ada data yang keluar ke API pihak ketiga.

Belum terukur / perlu pilot:

- `[isi setelah pilot]` jumlah pengguna aktif dan frekuensi pemakaian.
- `[isi setelah pilot]` penurunan waktu pencarian SOP (menit → detik).
- `[isi setelah pilot]` jumlah temuan yang benar vs false positive.
- `[isi setelah pilot]` penurunan temuan berulang setelah tindak lanjut.

---

## 7. Relevansi ke lowongan AI Specialist

| Kebutuhan lowongan | Bukti di proyek |
|---|---|
| RAG dengan rujukan | Jawaban + sitasi; evaluasi kesesuaian sumber |
| Menangani pertanyaan tanpa dukungan | Gerbang answerability + penolakan eksplisit |
| Pemeriksaan kepatuhan SOP | `compliance/` + endpoint `/compliance/check` |
| Pencatatan & tindak lanjut penyimpangan | `deviation`, `deviation_follow_up` |
| Otomasi dengan persetujuan manusia | `action_request`, `approval_event`, pemisahan tugas |
| Inbox tindak lanjut | `GET /notifications`: deviasi terbuka + aksi yang menunggu |
| Menerjemahkan SOP ke aturan yang bisa diuji | `rules.json` + CLI `compliance rules`/`check` (exit code 2 saat ada pelanggaran) |
| Integrasi API/DB | FastAPI + PostgreSQL + Qdrant |
| Pengujian kualitas | Eval RAG, red-team, unit/integration, smoke |
| Kerahasiaan & akses | On-prem, ACL tier, audit, redaksi rahasia |
| Batasan AI & human check | `unclear` tidak dipaksa lolos; approval wajib |

Yang belum: pengalaman maritim/IoT dan bukti adopsi pengguna nyata.

---

## 8. Rencana 30/60/90 hari (jika diterima)

- **30 hari**: sesuaikan aturan dengan SOP maritim, uji 20–30 laporan
  teranonimkan, ukur presisi temuan.
- **60 hari**: integrasi sumber data operasional (CSV/API), pilot 3–5 pengguna,
  ukur waktu dan kualitas tindak lanjut.
- **90 hari**: evaluasi biaya (lokal vs API berbayar), perluas aksi
  deterministik, siapkan laporan audit bulanan.

---

## 9. Versi tiga kalimat untuk CV

> Membangun asisten dokumen on-premise berbasis RAG dengan sitasi, ACL per
> tier, dan audit trail; menolak menjawab saat bukti tidak cukup. Menambahkan
> modul pemeriksaan kepatuhan SOP, pencatatan deviasi, dan gerbang persetujuan
> manusia untuk aksi yang mengubah keadaan. Seluruh klaim diuji dengan eval
> yang dapat dijalankan ulang (red-team 11/11, API smoke 18/18, unit test
> lulus), tanpa cloud dan tanpa GPU.

---

## 10. Yang tidak diklaim

- Bukan deployment produksi multi-tenant.
- Belum ada pengguna eksternal terverifikasi.
- Pemeriksaan kepatuhan masih rule-based; LLM assist belum diaktifkan.
- Domain contoh adalah SOP kunjungan, bukan operasional maritim.
