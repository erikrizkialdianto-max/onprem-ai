# Panduan kontribusi

## Lingkungan pengembangan

```powershell
git clone https://github.com/erikrizkialdianto-max/belajar-ai.git
cd belajar-ai
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

PostgreSQL diperlukan untuk API dan uji integrasi. Lihat README bagian
"PostgreSQL portable".

## Sebelum membuka pull request

```powershell
python -m pytest tests -q          # unit + integrasi (integrasi di-skip tanpa DB)
python -m ruff check src scripts tests
python -m ruff format --check src scripts tests
python scripts\eval_redteam.py     # wajib 11/11
```

Bila mengubah retrieval atau ACL, sertakan juga:

```powershell
python scripts\eval_bersih.py      # jangan tuning pada set ini
python scripts\eval_qdrant.py      # bila menyentuh backend Qdrant
python scripts\smoke_api.py        # API + DB berjalan
```

## Aturan yang tidak boleh dilanggar

1. **Jangan menyetel pada set uji bersih.** `scripts/eval_bersih.py` adalah
   pengukur, bukan bahan latihan. Perubahan parameter harus divalidasi di set
   pengembangan.
2. **Angka harus bisa dijalankan ulang.** Jangan menulis metrik tanpa perintah
   yang menghasilkannya. Jangan menyembunyikan hasil negatif.
3. **Tier tidak pernah dari input klien.** Hanya dari sesi terautentikasi.
4. **Fail-closed.** Metadata akses yang hilang berarti `restricted`.
5. **Rahasia tidak masuk log.** Jangan mencetak token, password, atau isi
   `.env`.

## Gaya kode

- Python 3.11+, format `ruff format` (lebar 88), lint `ruff check`.
- Nama domain memakai bahasa Indonesia (`pertanyaan`, `jawaban`, `dokumen`),
  komentar dan pesan error juga. Istilah teknis tetap bahasa Inggris.
- Fungsi publik diberi docstring singkat; hindari komentar yang mengulang kode.
- Tidak menambah dependensi berat (torch, transformers) tanpa diskusi.

## Commit

Format Conventional Commits:

```
feat(rag): filter tier di dalam query Qdrant
fix(auth): cabut sesi saat password diganti
docs(api): contoh respons penolakan
test(db): cakupan audit event
```

## Melaporkan bug

Sertakan: versi commit, langkah reproduksi, output yang diharapkan vs aktual,
dan apakah PostgreSQL/Qdrant aktif. Untuk masalah keamanan, ikuti
[SECURITY.md](SECURITY.md), bukan issue publik.
