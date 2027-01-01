"""
Uji variasi kata: recall@4 sebelum/sesudah perluasan sinonim retrieval.

Setiap pertanyaan punya kata kunci jawaban: hit bila ADA chunk di top-4 yang
memuat semua kata kunci itu. Korpus yang diharapkan adalah korpus web resmi
(data/docs/web) — set ini tidak berlaku untuk index seed-only.

Jalankan:  python scripts/eval_retrieval_varian.py
"""

import time

import _bootstrap  # noqa: F401
from kasus_eval import KASUS  # noqa: E402

from onprem_ai import settings  # noqa: E402
from onprem_ai.rag.retrieval import retrieve  # noqa: E402

# (pertanyaan, [kata kunci yang harus ada bersama dalam satu chunk])


def _ukur(label):
    mulai = time.perf_counter()
    kena = 0
    for tanya, kunci in KASUS:
        hasil = retrieve(tanya, 4, "restricted", "default")
        teks = [
            (h["chunk"]["heading"] + " " + h["chunk"]["text"]).lower() for h in hasil
        ]
        if any(all(k.lower() in t for k in kunci) for t in teks):
            kena += 1
    detik = (time.perf_counter() - mulai) / len(KASUS) * 1000
    print(f"{label:34s} recall@4 {kena}/{len(KASUS)}  latensi/query {detik:.0f} ms")
    return kena


def main():
    sinonim_asli = dict(settings.SINONIM_RETRIEVAL)
    try:
        settings.SINONIM_RETRIEVAL = {}
        _ukur("tanpa sinonim")
        settings.SINONIM_RETRIEVAL = sinonim_asli
        _ukur("dengan sinonim retrieval")
    finally:
        settings.SINONIM_RETRIEVAL = sinonim_asli


if __name__ == "__main__":
    main()
