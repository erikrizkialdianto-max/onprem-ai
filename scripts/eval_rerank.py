"""
Bandingkan baseline hybrid vs hybrid + reranker pada SET UJI BERSIH yang sama.

Set ini sudah dipakai melaporkan 91,7% untuk baseline, jadi ini perbandingan
A/B pada soal identik — bukan estimasi bebas. Ambang reranker dipilih di data
latih (lihat train_reranker.py), BUKAN di sini.

Jalankan:  python scripts/eval_rerank.py
"""

import _bootstrap  # noqa: F401

from onprem_ai.rag.acl import TANPA_ACL_EVAL
from onprem_ai.rag.rerank import jawab_rerank, muat_model, retrieve_rerank  # noqa: E402
from onprem_ai.rag.retrieval import (
    jawab,  # noqa: E402
    retrieve,  # noqa: E402
)

SET_UJI = [
    (
        "Kalau ada serangan prompt injection, itu diuji di fase berapa?",
        "kebijakan_keamanan.md",
        "Fase 6",
    ),
    (
        "Apakah agent boleh mengirim email sendiri tanpa izin?",
        "kebijakan_keamanan.md",
        "persetujuan",
    ),
    ("Produk apa yang dipakai untuk plafon dan tahan air?", "produk.md", "PVC"),
    (
        "Berapa persen retur maksimal agar produk baru lolos uji?",
        "produk.md",
        "5 persen",
    ),
    (
        "Apa yang terjadi kalau produk baru tidak memenuhi target?",
        "produk.md",
        "dihentikan",
    ),
    (
        "Bagaimana cara mengembalikan data kalau hilang?",
        "faq_operasional.md",
        "tarik data",
    ),
    (
        "Apa tanda bahwa skema Google Sheet perlu diperbarui?",
        "faq_operasional.md",
        "setupAllSheets",
    ),
    (
        "Apa yang harus dibawa saat survei ulang toko baru?",
        "sop_kunjungan.md",
        "sampel",
    ),
    (
        "Apakah boleh menyimpan token di JavaScript browser?",
        "faq_operasional.md",
        "token",
    ),
    ("Mengapa disk harus dienkripsi?", "kebijakan_keamanan.md", "enkripsi"),
    ("Berapa lama data lokal di browser bertahan?", "faq_operasional.md", "cache"),
    ("Apa itu selang Trilliun?", "produk.md", "selang"),
    ("Siapa pemilik saham perusahaan ini?", None, None),
    ("Berapa omzet perusahaan tahun lalu?", None, None),
]


def jalankan(nama, fungsi, urut):
    benar = sumber_ok = 0
    tolak = tolak_benar = 0
    gagal = []
    print("=" * 78)
    print(f"MODE: {nama}")
    print("=" * 78)

    for tanya, sumber, kunci in SET_UJI:
        hasil = fungsi(tanya)
        if sumber is None:
            tolak += 1
            ditolak = hasil["skor_teratas"] == 0.0 or not hasil["sitasi"]
            tolak_benar += 1 if ditolak else 0
            print(
                f"[{'OK  ' if ditolak else 'GAGAL'}] {tanya[:50]:50s} -> ditolak={ditolak}"
            )
            continue

        sumber_dapat = hasil["sitasi"][0]["sumber"] if hasil["sitasi"] else "-"
        sumber_ok += 1 if sumber_dapat == sumber else 0
        ada = kunci.lower() in hasil["jawaban"].lower()
        benar += 1 if ada else 0
        if not ada:
            gagal.append(tanya)
        print(f"[{'OK  ' if ada else 'GAGAL'}] {tanya[:50]:50s} -> {sumber_dapat}")

    n = len([1 for _, s, _ in SET_UJI if s])
    print("-" * 78)
    print(f"Jawaban benar   : {benar}/{n} ({benar / n * 100:.1f}%)")
    print(f"Sumber benar    : {sumber_ok}/{n} ({sumber_ok / n * 100:.1f}%)")
    print(f"Penolakan benar : {tolak_benar}/{tolak}")
    if gagal:
        print("Gagal:")
        for g in gagal:
            print(f"  - {g}")
    print()
    return {
        "benar": benar,
        "n": n,
        "sumber": sumber_ok,
        "tolak": tolak_benar,
        "total_tolak": tolak,
    }


def rank1(nama, ambil):
    """Apakah chunk sumber teratas = sumber yang benar? (retrieval saja)"""
    benar = 0
    n = 0
    for tanya, sumber, _ in SET_UJI:
        if sumber is None:
            continue
        n += 1
        hasil = ambil(tanya)
        if hasil and hasil[0]["chunk"]["source"] == sumber:
            benar += 1
    print(f"Rank-1 sumber ({nama}): {benar}/{n}")
    return benar, n


if __name__ == "__main__":
    paket = muat_model()
    print(f"Ambang reranker: {paket['ambang']:.2f}")
    print(f"Meta latih     : {paket['meta']}")
    print()

    a = jalankan("baseline hybrid (jawab)", jawab, None)
    b = jalankan("hybrid + reranker (jawab_rerank)", jawab_rerank, None)

    print("=" * 78)
    print("PERBANDINGAN")
    print("=" * 78)
    print(
        f"Jawaban benar   : baseline {a['benar']}/{a['n']} -> rerank {b['benar']}/{b['n']}"
    )
    print(
        f"Sumber benar    : baseline {a['sumber']}/{a['n']} -> rerank {b['sumber']}/{b['n']}"
    )
    print(
        f"Penolakan benar : baseline {a['tolak']}/{a['total_tolak']} -> rerank {b['tolak']}/{b['total_tolak']}"
    )
    print()
    rank1("baseline", lambda q: retrieve(q, 8, user_tier=TANPA_ACL_EVAL))
    rank1("rerank", lambda q: retrieve_rerank(q, 8, user_tier=TANPA_ACL_EVAL))
