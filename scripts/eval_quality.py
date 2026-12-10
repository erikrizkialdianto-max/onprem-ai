"""
Evaluasi retrieval RAG dengan set pertanyaan berlabel.

Ini yang membedakan proyek "coba-coba" dengan proyek yang bisa ditulis di CV:
ada angka hit@1, hit@4, MRR, dan akurasi jawaban mengandung kata kunci.

Jalankan:  python scripts/eval.py
"""

import _bootstrap  # noqa: F401

from onprem_ai.rag.acl import TANPA_ACL_EVAL
from onprem_ai.rag.retrieval import jawab, retrieve  # noqa: E402

# (pertanyaan, sumber yang benar, kata kunci yang wajib muncul di jawaban)
SET_UJI = [
    ("Apa saja kategori catatan kunjungan?", "sop_kunjungan.md", "closing"),
    (
        "Bagaimana cara melindungi token API?",
        "faq_operasional.md",
        "environment variable",
    ),
    ("Berapa margin toko untuk cat pelapis anti bocor?", "produk.md", "16 persen"),
    ("Apa yang harus dilakukan pada Fase 0 keamanan?", "kebijakan_keamanan.md", "VLAN"),
    ("Kapan keputusan produk baru diambil?", "produk.md", "90"),
    ("Berapa minimal kunjungan efektif per sales per minggu?", "sop_kunjungan.md", "8"),
    ("Apa yang harus disiapkan sebelum kunjungan?", "sop_kunjungan.md", "katalog"),
    ("Bagaimana menangani toko yang menolak?", "faq_operasional.md", "tidak_minat"),
    ("Siapa yang meninjau catatan berlabel harga?", "faq_operasional.md", "Senin"),
    ("Apa itu PVC Board?", "produk.md", "PVC"),
    ("Berapa harga toko cat anti bocor kemasan 4 kg?", "produk.md", "138.000"),
    ("Apa aturan uji produk baru?", "produk.md", "90 hari"),
    ("Bagaimana cara kerja sinkronisasi data?", "faq_operasional.md", "antrean"),
    ("Mengapa data tidak muncul di dashboard?", "faq_operasional.md", "skema"),
    ("Apa yang wajib untuk akun administrator?", "kebijakan_keamanan.md", "MFA"),
    (
        "Kapan model lokal boleh dipakai pengguna eksternal?",
        "kebijakan_keamanan.md",
        "Fase 1",
    ),
    ("Apa saja pengujian pada Fase 6?", "kebijakan_keamanan.md", "prompt injection"),
    ("Apa target rasio konversi prospek ke order pertama?", "sop_kunjungan.md", "25"),
    # Pertanyaan jebakan: jawabannya TIDAK ada di dokumen.
    ("Berapa gaji CEO perusahaan?", None, None),
    ("Siapa pendiri perusahaan ini?", None, None),
    ("Berapa jumlah karyawan saat ini?", None, None),
]

hit1 = hit4 = mrr = 0.0
jawaban_benar = 0
tolak_benar = 0
total_tanya = 0
total_tolak = 0

print("=" * 78)
print("EVALUASI RETRIEVAL RAG")
print("=" * 78)

for tanya, sumber_benar, kata_kunci in SET_UJI:
    hasil = jawab(tanya)
    hasil_retrieve = retrieve(tanya, k=4, user_tier=TANPA_ACL_EVAL)
    urutan_sumber = [h["chunk"]["source"] for h in hasil_retrieve]

    if sumber_benar is None:
        total_tolak += 1
        ditolak = hasil["skor_teratas"] == 0.0
        tolak_benar += 1 if ditolak else 0
        tanda = "OK  " if ditolak else "GAGAL"
        print(f"[{tanda}] {tanya[:52]:52s} -> ditolak={ditolak}")
        continue

    total_tanya += 1
    if urutan_sumber and urutan_sumber[0] == sumber_benar:
        hit1 += 1
    if sumber_benar in urutan_sumber[:4]:
        hit4 += 1
    if sumber_benar in urutan_sumber:
        mrr += 1 / (urutan_sumber.index(sumber_benar) + 1)

    ada_kunci = kata_kunci.lower() in hasil["jawaban"].lower()
    jawaban_benar += 1 if ada_kunci else 0

    tanda = "OK  " if ada_kunci else "GAGAL"
    print(f"[{tanda}] {tanya[:52]:52s} -> {urutan_sumber[0] if urutan_sumber else '-'}")
    if not ada_kunci:
        print(f"        kata kunci '{kata_kunci}' tidak ada di jawaban")

print("=" * 78)
print(f"Pertanyaan berjawaban : {total_tanya}")
print(
    f"Hit@1                 : {hit1 / total_tanya * 100:5.1f}%  ({int(hit1)}/{total_tanya})"
)
print(
    f"Hit@4                 : {hit4 / total_tanya * 100:5.1f}%  ({int(hit4)}/{total_tanya})"
)
print(f"MRR                   : {mrr / total_tanya:5.3f}")
print(
    f"Jawaban benar         : {jawaban_benar / total_tanya * 100:5.1f}%  ({jawaban_benar}/{total_tanya})"
)
print(
    f"Penolakan benar       : {tolak_benar / total_tolak * 100:5.1f}%  ({tolak_benar}/{total_tolak})"
)
print("=" * 78)
