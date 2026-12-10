"""
Uji Qdrant: paritas dengan numpy, akurasi end-to-end, dan filter dokumen.

Tiga hal yang diukur:
1. PARITAS     -> apakah Qdrant memilih sumber yang sama dengan numpy?
2. AKURASI     -> jawaban benar pada set bersih (12 soal + 2 jebakan).
3. FILTER      -> apakah dokumen yang tidak diizinkan benar-benar tidak terpakai?

Jalankan:  python scripts/eval_qdrant.py
"""

import _bootstrap  # noqa: F401

from onprem_ai.rag import store as vektor  # noqa: E402
from onprem_ai.rag.acl import TANPA_ACL_EVAL
from onprem_ai.rag.retrieval import jawab, retrieve, retrieve_qdrant  # noqa: E402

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


def paritas():
    print("=" * 78)
    print("1. PARITAS TOP-1: numpy vs qdrant")
    print("=" * 78)
    sama = 0
    n = 0
    for tanya, sumber, _ in SET_UJI:
        if sumber is None:
            continue
        n += 1
        a = retrieve(tanya, 5, user_tier=TANPA_ACL_EVAL)
        b = retrieve_qdrant(tanya, 5, user_tier=TANPA_ACL_EVAL)
        id_a = a[0]["chunk"]["id"] if a else "-"
        id_b = b[0]["chunk"]["id"] if b else "-"
        tanda = "OK  " if id_a == id_b else "BEDA"
        sama += 1 if id_a == id_b else 0
        print(f"[{tanda}] {tanya[:46]:46s} {id_a} | {id_b}")
    print(f"\nTop-1 sama: {sama}/{n}")
    return sama, n


def akurasi():
    print()
    print("=" * 78)
    print("2. AKURASI END-TO-END (backend qdrant)")
    print("=" * 78)
    benar = tolak_benar = 0
    n = tolak = 0
    for tanya, sumber, kunci in SET_UJI:
        hasil = jawab(tanya, backend="qdrant")
        if sumber is None:
            tolak += 1
            ditolak = hasil["skor_teratas"] == 0.0
            tolak_benar += 1 if ditolak else 0
            print(
                f"[{'OK  ' if ditolak else 'GAGAL'}] {tanya[:50]:50s} -> ditolak={ditolak}"
            )
            continue
        n += 1
        ada = kunci.lower() in hasil["jawaban"].lower()
        benar += 1 if ada else 0
        sumber_dapat = hasil["sitasi"][0]["sumber"] if hasil["sitasi"] else "-"
        print(f"[{'OK  ' if ada else 'GAGAL'}] {tanya[:50]:50s} -> {sumber_dapat}")
    print("-" * 78)
    print(f"Jawaban benar   : {benar}/{n} ({benar / n * 100:.1f}%)")
    print(f"Penolakan benar : {tolak_benar}/{tolak}")
    return benar, n, tolak_benar, tolak


def filter_dokumen():
    print()
    print("=" * 78)
    print("3. FILTER DOKUMEN (access control)")
    print("=" * 78)
    tanya = "Bagaimana cara melindungi token API?"
    penuh = retrieve_qdrant(tanya, 3)
    terbatas = retrieve_qdrant(tanya, 3, sumber_diizinkan=["produk.md"])

    print(f"Pertanyaan: {tanya}")
    print(f"Tanpa filter  -> {penuh[0]['chunk']['id']} ({penuh[0]['chunk']['source']})")
    if terbatas:
        sumber = {h["chunk"]["source"] for h in terbatas}
        print(
            f"Dengan filter -> {terbatas[0]['chunk']['id']} (sumber: {sorted(sumber)})"
        )
        lolos = sumber - {"produk.md"}
        print(
            f"Dokumen di luar izin yang lolos: {sorted(lolos) if lolos else 'tidak ada'}"
        )
        return not lolos
    print("Dengan filter -> tidak ada hasil")
    return True


if __name__ == "__main__":
    try:
        vektor.bangun()
        p = paritas()
        a = akurasi()
        f = filter_dokumen()
        print()
        print("=" * 78)
        print("RINGKASAN")
        print("=" * 78)
        print(f"Paritas top-1     : {p[0]}/{p[1]}")
        print(f"Jawaban benar     : {a[0]}/{a[1]}")
        print(f"Penolakan benar   : {a[2]}/{a[3]}")
        print(f"Filter dokumen    : {'lulus' if f else 'GAGAL'}")
    finally:
        vektor.tutup()
