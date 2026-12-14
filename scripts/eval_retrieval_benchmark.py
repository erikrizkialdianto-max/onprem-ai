"""Evaluasi retrieval pada benchmark beku yang tidak dipakai untuk tuning.

Jalankan setelah ingest:
    python scripts/eval_retrieval_benchmark.py

Metrik:
- Hit@1/3/5: minimal satu sumber gold muncul pada top-k.
- MRR: reciprocal rank sumber gold pertama.
- Source recall@5: proporsi semua sumber gold yang ditemukan pada top-5.
- Answerable recall: pertanyaan yang seharusnya bisa dijawab dan tidak ditolak.
- Abstention precision: pertanyaan di luar cakupan yang ditolak tanpa sitasi.

Benchmark ini adalah evaluasi, bukan data latih. Jangan memilih bobot, ambang,
atau fitur berdasarkan hasil benchmark ini.
"""

import json
from collections import defaultdict
from pathlib import Path

import _bootstrap  # noqa: F401

from onprem_ai.rag.acl import TANPA_ACL_EVAL
from onprem_ai.rag.retrieval import jawab, retrieve  # noqa: E402

DATASET = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "datasets"
    / "retrieval_benchmark_v1.jsonl"
)
K = 5


def load_dataset():
    rows = [
        json.loads(line)
        for line in DATASET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("ID benchmark duplikat")
    for row in rows:
        if not row.get("question") or not isinstance(row.get("gold_sources"), list):
            raise ValueError(f"Skema benchmark tidak valid: {row.get('id')}")
        if row["answerable"] != bool(row["gold_sources"]):
            raise ValueError(f"answerable/gold_sources tidak konsisten: {row['id']}")
    return rows


def evaluate(rows):
    overall = defaultdict(list)
    by_category = defaultdict(lambda: defaultdict(list))
    failures = []

    for row in rows:
        ranked = retrieve(row["question"], k=K, user_tier=TANPA_ACL_EVAL)
        ranked_sources = [item["chunk"]["source"] for item in ranked]
        gold = set(row["gold_sources"])
        hit_ranks = [i + 1 for i, source in enumerate(ranked_sources) if source in gold]
        answer = jawab(row["question"], user_tier=TANPA_ACL_EVAL)
        accepted = bool(answer.get("sitasi"))

        if row["answerable"]:
            first_rank = min(hit_ranks) if hit_ranks else None
            hit_values = {k: bool(hit_ranks and first_rank <= k) for k in (1, 3, 5)}
            source_recall = len(gold.intersection(ranked_sources)) / len(gold)
            reciprocal_rank = 1.0 / first_rank if first_rank else 0.0
            for metric, value in {
                "hit1": hit_values[1],
                "hit3": hit_values[3],
                "hit5": hit_values[5],
                "mrr": reciprocal_rank,
                "source_recall5": source_recall,
                "answerable_recall": accepted,
            }.items():
                overall[metric].append(float(value))
                by_category[row["category"]][metric].append(float(value))
            if not hit_values[5] or not accepted:
                failures.append((row["id"], row["question"], ranked_sources, accepted))
        else:
            abstained = not accepted
            overall["abstention_precision"].append(float(abstained))
            by_category[row["category"]]["abstention_precision"].append(
                float(abstained)
            )
            if not abstained:
                failures.append((row["id"], row["question"], ranked_sources, accepted))

    return overall, by_category, failures


def pct(values):
    return 100.0 * sum(values) / len(values) if values else 0.0


def report(rows, overall, by_category, failures):
    answerable = sum(row["answerable"] for row in rows)
    unanswerable = len(rows) - answerable
    print("=" * 78)
    print("RAG RETRIEVAL BENCHMARK v1 — EVALUASI, BUKAN DATA TUNING")
    print("=" * 78)
    print(
        f"Total pertanyaan : {len(rows)} ({answerable} answerable, {unanswerable} out-of-scope)"
    )
    print(f"Hit@1            : {pct(overall['hit1']):5.1f}%")
    print(f"Hit@3            : {pct(overall['hit3']):5.1f}%")
    print(f"Hit@5            : {pct(overall['hit5']):5.1f}%")
    print(f"MRR              : {sum(overall['mrr']) / len(overall['mrr']):.3f}")
    print(f"Source recall@5  : {pct(overall['source_recall5']):5.1f}%")
    print(f"Answerable recall: {pct(overall['answerable_recall']):5.1f}%")
    print(f"Abstention prec. : {pct(overall['abstention_precision']):5.1f}%")
    print("-" * 78)
    print("PER KATEGORI")
    for category in sorted(by_category):
        metrics = by_category[category]
        if "hit1" in metrics:
            print(
                f"{category:18s} n={len(metrics['hit1']):2d} "
                f"H@1={pct(metrics['hit1']):5.1f}% "
                f"H@5={pct(metrics['hit5']):5.1f}% "
                f"MRR={sum(metrics['mrr']) / len(metrics['mrr']):.3f} "
                f"jawab={pct(metrics['answerable_recall']):5.1f}%"
            )
        else:
            print(
                f"{category:18s} n={len(metrics['abstention_precision']):2d} "
                f"abstain={pct(metrics['abstention_precision']):5.1f}%"
            )
    print("-" * 78)
    print(f"Kasus perlu ditinjau: {len(failures)}")
    for case_id, question, sources, accepted in failures:
        print(f"[{case_id}] {question}")
        print(f"    top-{K}={sources}; accepted={accepted}")
    print("=" * 78)


if __name__ == "__main__":
    dataset = load_dataset()
    overall, by_category, failures = evaluate(dataset)
    report(dataset, overall, by_category, failures)
