"""
Bandingkan model embedding pada set variasi 16 pertanyaan yang sama
(scripts/eval_retrieval_varian.py:KASUS), HANYA dari sisi embedding
(peringkat cosine murni) — index aktif tidak ditimpa apa pun.

  python scripts/eval_embedding.py --model potion
  python scripts/eval_embedding.py --model e5       # butuh sentence-transformers
  python scripts/eval_embedding.py --model bge-m3   # butuh RAM besar

Laporkan selalu: recall@4, waktu embed kueri, RAM proses (RSS).
Mengganti model produksi berarti embed ulang SEMUA chunk dan kalibrasi
ulang ambang skor — rentang skor tiap model berbeda.
"""

import argparse
import sys
import time

import _bootstrap  # noqa: F401
import joblib  # noqa: E402
import numpy as np  # noqa: E402
from kasus_eval import KASUS  # noqa: E402

from onprem_ai import settings  # noqa: E402


def _rss_mb() -> float:
    import psutil

    return psutil.Process().memory_info().rss / 1024 / 1024


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=("potion", "e5", "bge"), required=True)
    args = parser.parse_args()

    muat = joblib.load(settings.INDEX_PATH)
    chunks = muat["chunks"]
    teks = [f"{c['heading']}. {c['text']}" for c in chunks]
    print(f"chunk: {len(chunks)} | RSS awal: {_rss_mb():.0f} MB")

    if args.model == "potion":
        from model2vec import StaticModel

        model = StaticModel.from_pretrained(settings.MODEL_EMBEDDING)
        passages = teks
        queries = [q for q, _ in KASUS]
        encode = lambda batch: np.asarray(model.encode(batch), dtype="float32")  # noqa: E731
    elif args.model == "e5":
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer("intfloat/multilingual-e5-small")
        passages = [f"passage: {t}" for t in teks]
        queries = [f"query: {q}" for q, _ in KASUS]
        encode = lambda batch: model.encode(batch, normalize_embeddings=True)  # noqa: E731
    else:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer("BAAI/bge-m3")
        passages = teks
        queries = [q for q, _ in KASUS]
        encode = lambda batch: model.encode(batch, normalize_embeddings=True)  # noqa: E731

    t0 = time.perf_counter()
    matriks = encode(passages)
    t_passage = time.perf_counter() - t0
    print(
        f"embed passage: {t_passage:.1f} dtk ({t_passage / len(passages) * 1000:.0f} ms/chunk) RSS {_rss_mb():.0f} MB"
    )

    matriks = np.asarray(matriks, dtype="float32")
    norma = np.linalg.norm(matriks, axis=1, keepdims=True)
    matriks = matriks / (norma + 1e-9)

    kena = 0
    t_kueri = 0.0
    for (tanya, kunci), kueri in zip(KASUS, queries):
        t0 = time.perf_counter()
        v = np.asarray(encode([kueri]), dtype="float32")[0]
        t_kueri += time.perf_counter() - t0
        v = v / (np.linalg.norm(v) + 1e-9)
        skor = matriks @ v
        top4 = np.argsort(-skor)[:4]
        hit = any(
            all(
                k.lower() in (chunks[i]["heading"] + " " + chunks[i]["text"]).lower()
                for k in kunci
            )
            for i in top4
        )
        kena += 1 if hit else 0
        print(f"  {'HIT ' if hit else 'MISS'} {tanya[:56]}")
    print(
        f"MODEL {args.model}: recall@4 {kena}/{len(KASUS)} | "
        f"embed kueri rata-rata {t_kueri / len(KASUS) * 1000:.0f} ms | "
        f"RSS akhir {_rss_mb():.0f} MB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
