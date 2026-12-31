"""
Bandingkan ekstraktif vs beberapa model Ollama pada SET PENGEMBANGAN yang sama.

Metrik per mode: akurat (kunci jawaban ada di teks DAN sitasi cocok sumber),
tepat menolak (tidak ada sitasi), sitasi benar, latensi median.
Set ini BUKAN held-out dan bukan angka produksi — hanya perbandingan relatif
antar-mode pada soal yang sama. Hold-out tetap tidak disentuh untuk tuning.

Jalankan (Ollama harus hidup):
  python scripts/eval_generatif.py --model qwen2.5:1.5b --model qwen2.5:3b
Tanpa --model: hanya ekstraktif + model default RAG_MODEL.
"""

import argparse
import statistics
import time

import _bootstrap  # noqa: F401

from onprem_ai.rag import generate  # noqa: E402
from onprem_ai.rag.retrieval import jawab as jawab_ekstraktif  # noqa: E402

# (pertanyaan, sumber_harapkan, kata_kunci) — harus dijawab
HARUS_DIJAWAB = [
    (
        "Kalau ada serangan prompt injection, itu diuji di fase berapa?",
        "kebijakan_keamanan.md",
        "Fase 6",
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
    ("Siapa yang meninjau catatan kunjungan?", "faq_operasional.md", "manajer"),
]

HARUS_DITOLAK = [
    "Berapa omzet perusahaan tahun lalu?",
    "Siapa nama CEO perusahaan?",
    "Berapa persen pangsa pasar kita di Jawa Barat?",
    "Harga ON Bold berapa per slop di Malang sekarang?",
]


def _nilai(hasil, kunci=None, sumber=None):
    sitasi = [s.get("sumber") for s in hasil.get("sitasi") or []]
    teks = (hasil.get("jawaban") or "").lower()
    if kunci is not None:
        return (
            bool(sitasi)
            and kunci.lower() in teks
            and (sumber in sitasi if sumber else True)
        )
    return not sitasi


def _ukur(label, fungsi):
    latensi = []
    benar = 0
    for tanya, sumber, kunci in HARUS_DIJAWAB:
        mulai = time.perf_counter()
        try:
            hasil = fungsi(tanya)
        except Exception as exc:  # model mati: catat gagal, jangan karang angka
            print(f"  [{label}] ERROR {tanya[:40]}: {exc}")
            hasil = {}
        latensi.append(time.perf_counter() - mulai)
        benar += 1 if _nilai(hasil, kunci, sumber) else 0
    tolak = 0
    for tanya in HARUS_DITOLAK:
        try:
            hasil = fungsi(tanya)
        except Exception:
            hasil = {}
        tolak += 1 if _nilai(hasil) else 0
    print(
        f"{label:28s} akurat {benar}/{len(HARUS_DIJAWAB)}  "
        f"tolak-tepat {tolak}/{len(HARUS_DITOLAK)}  "
        f"latensi median {statistics.median(latensi):.2f}d"
    )
    return {
        "mode": label,
        "akurat": benar,
        "tolak": tolak,
        "latensi_median": round(statistics.median(latensi), 2),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="append", default=[])
    args = parser.parse_args()
    hasil = []
    hasil.append(
        _ukur("ekstraktif", lambda q: jawab_ekstraktif(q, k=4, user_tier="restricted"))
    )
    for model in args.model or [generate.MODEL]:
        generate.MODEL = model
        hasil.append(
            _ukur(
                f"llm:{model}",
                lambda q: generate.jawab_llm(q, k=4, user_tier="restricted"),
            )
        )
    print("\nRingkasan JSON:")
    import json

    print(json.dumps(hasil, ensure_ascii=False))


if __name__ == "__main__":
    main()
