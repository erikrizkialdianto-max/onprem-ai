"""Statistik inferensial untuk bukti evaluasi On-Prem AI.

Skrip ini melengkapi ``eval_classification.py`` dan
``eval_retrieval_benchmark.py`` dengan:

1. Interval kepercayaan 95% (bootstrap percentile) untuk akurasi dan
   F1-macro klasifikasi, ditambah rata-rata +/- simpangan baku per ulangan
   repeated stratified 5-fold.
2. Uji McNemar eksak (dua sisi) yang membandingkan pipeline lengkap
   (fitur kata + karakter) terhadap baseline TF-IDF kata saja pada prediksi
   out-of-fold yang sama.
3. Interval Wilson 95% untuk metrik biner retrieval (Hit@k, answerable recall,
   abstention precision) agar proporsi 100% pada n kecil tidak dilaporkan
   dengan CI bootstrap yang semu-sempit.
4. Statistik deskriptif latensi in-process ``jawab()`` (mean, median, p95)
   pada benchmark retrieval.

Jalankan:
    python scripts/eval_stats.py
    python scripts/eval_stats.py --json storage/eval_stats.json

Batas jujur:
- Prediksi out-of-fold berasal dari 5 ulangan CV pada data yang sama,
  sehingga sampel tidak sepenuhnya independen; CI bootstrap adalah perkiraan
  variabilitas sampel, bukan generalisasi ke data produksi.
- Benchmark retrieval dijalankan pada korpus 6 dokumen repo dan index lokal
  ``storage/index.joblib``; jika index belum ada, bagian retrieval dilewati.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from onprem_ai import settings  # noqa: E402
from onprem_ai.nlp.train import buat_pipeline  # noqa: E402

LIPATAN = 5
ULANGAN = 5
BOOTSTRAP = 2000
SEED = 42
Z95 = 1.959963984540054


# --------------------------------------------------------------------------- #
# Fungsi statistik murni (diuji di tests/test_eval_stats.py)
# --------------------------------------------------------------------------- #
def mayoritas(votes: list[list[str]]) -> list[str]:
    """Ambil modus per baris suara (setiap baris = satu sampel)."""
    hasil = []
    for baris in votes:
        hitung = Counter(baris)
        maks = max(hitung.values())
        pemenang = [label for label, n in hitung.items() if n == maks]
        hasil.append(sorted(pemenang)[0])
    return hasil


def bootstrap_ci_metrik(
    y_true,
    y_pred,
    metrik,
    n_boot: int = BOOTSTRAP,
    seed: int = SEED,
    alpha: float = 0.05,
) -> dict[str, float]:
    """CI percentile bootstrap untuk metrik berbentuk f(y_true, y_pred)."""
    yt = np.asarray(y_true, dtype=object)
    yp = np.asarray(y_pred, dtype=object)
    if len(yt) != len(yp):
        raise ValueError("Panjang y_true dan y_pred harus sama")
    if len(yt) == 0:
        raise ValueError("Data kosong tidak dapat di-bootstrap")
    rng = np.random.default_rng(seed)
    n = len(yt)
    nilai = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        idx = rng.integers(0, n, size=n)
        nilai[i] = metrik(yt[idx], yp[idx])
    lo, hi = np.quantile(nilai, [alpha / 2, 1 - alpha / 2])
    return {
        "estimate": float(metrik(yt, yp)),
        "lo": float(lo),
        "hi": float(hi),
    }


def bootstrap_ci_rata_rata(
    values,
    n_boot: int = BOOTSTRAP,
    seed: int = SEED,
    alpha: float = 0.05,
) -> dict[str, float]:
    """CI percentile bootstrap untuk rata-rata sebuah sampel."""
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        raise ValueError("Data kosong tidak dapat di-bootstrap")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, arr.size, size=(n_boot, arr.size))
    rata = arr[idx].mean(axis=1)
    lo, hi = np.quantile(rata, [alpha / 2, 1 - alpha / 2])
    return {"estimate": float(arr.mean()), "lo": float(lo), "hi": float(hi)}


def mcnemar_exact(b: int, c: int) -> float:
    """Nilai p dua sisi uji McNemar eksak dari dua sel diskordan.

    b = model benar, baseline salah; c = model salah, baseline benar.
    Memakai distribusi Binomial(n=b+c, p=0.5) tanpa dependensi SciPy.
    """
    if b < 0 or c < 0:
        raise ValueError("b dan c tidak boleh negatif")
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    ekor = sum(math.comb(n, i) for i in range(k + 1))
    p = min(1.0, 2.0 * ekor / (2**n))
    return float(p)


def wilson_interval(sukses: int, total: int, z: float = Z95) -> dict[str, float]:
    """Interval Wilson 95% untuk proporsi biner (lebih jujur pada n kecil)."""
    if total <= 0:
        raise ValueError("total harus > 0")
    if sukses < 0 or sukses > total:
        raise ValueError("sukses harus di antara 0 dan total")
    p = sukses / total
    z2 = z * z
    penyebut = 1 + z2 / total
    pusat = (p + z2 / (2 * total)) / penyebut
    setengah = z * math.sqrt((p * (1 - p) + z2 / (4 * total)) / total) / penyebut
    return {
        "estimate": float(p),
        "lo": float(max(0.0, pusat - setengah)),
        "hi": float(min(1.0, pusat + setengah)),
    }


def ringkasan_latensi(values_ms) -> dict[str, float]:
    """Statistik deskriptif latensi dalam milidetik."""
    arr = np.asarray(values_ms, dtype=float)
    if arr.size == 0:
        raise ValueError("Data latensi kosong")
    return {
        "n": int(arr.size),
        "mean": float(arr.mean()),
        "median": float(np.median(arr)),
        "p95": float(np.percentile(arr, 95)),
        "min": float(arr.min()),
        "max": float(arr.max()),
    }


def _f1_macro(y_true, y_pred) -> float:
    return float(f1_score(y_true, y_pred, average="macro", zero_division=0))


def _akurasi(y_true, y_pred) -> float:
    return float((np.asarray(y_true) == np.asarray(y_pred)).mean())


# --------------------------------------------------------------------------- #
# Evaluasi klasifikasi
# --------------------------------------------------------------------------- #
def _buat_baseline() -> Pipeline:
    """Baseline TF-IDF kata (unigram) + Logistic Regression yang sama."""
    return Pipeline(
        [
            ("fitur", TfidfVectorizer(ngram_range=(1, 1), min_df=1, sublinear_tf=True)),
            (
                "klasifikasi",
                LogisticRegression(
                    C=2.0,
                    max_iter=2000,
                    class_weight="balanced",
                    random_state=SEED,
                ),
            ),
        ]
    )


def _prediksi_cv(X, y, buat_model) -> np.ndarray:
    cv = RepeatedStratifiedKFold(n_splits=LIPATAN, n_repeats=ULANGAN, random_state=SEED)
    votes = np.empty((len(y), ULANGAN), dtype=object)
    for ulangan, (latih, uji) in enumerate(cv.split(X, y)):
        model = buat_model()
        model.fit(X[latih], y[latih])
        votes[uji, ulangan // LIPATAN] = model.predict(X[uji])
    return votes


def jalankan_klasifikasi() -> dict:
    data = settings.DATASET_DIR / "catatan_kunjungan.csv"
    if not data.exists():
        print(f"[LEWAT] Dataset klasifikasi tidak ada: {data}")
        return {}
    df = pd.read_csv(data)
    X = df["teks"].astype(str).to_numpy()
    y = df["label"].astype(str).to_numpy()

    votes_model = _prediksi_cv(X, y, buat_pipeline)
    votes_baseline = _prediksi_cv(X, y, _buat_baseline)

    akurasi_ulangan = [_akurasi(y, votes_model[:, r]) for r in range(ULANGAN)]
    f1_ulangan = [_f1_macro(y, votes_model[:, r]) for r in range(ULANGAN)]

    pred_model = np.asarray(mayoritas(votes_model.tolist()), dtype=object)
    pred_base = np.asarray(mayoritas(votes_baseline.tolist()), dtype=object)

    ci_acc = bootstrap_ci_metrik(y, pred_model, _akurasi)
    ci_f1 = bootstrap_ci_metrik(y, pred_model, _f1_macro)
    ci_acc_base = bootstrap_ci_metrik(y, pred_base, _akurasi)
    ci_f1_base = bootstrap_ci_metrik(y, pred_base, _f1_macro)

    benar_model = pred_model == y
    benar_base = pred_base == y
    b = int(np.sum(benar_model & ~benar_base))
    c = int(np.sum(~benar_model & benar_base))

    hasil = {
        "n": int(len(y)),
        "jumlah_kelas": int(len(set(y))),
        "akurasi_ulangan": [float(v) for v in akurasi_ulangan],
        "f1_macro_ulangan": [float(v) for v in f1_ulangan],
        "akurasi_rata": float(np.mean(akurasi_ulangan)),
        "akurasi_sd": float(np.std(akurasi_ulangan, ddof=1)),
        "f1_rata": float(np.mean(f1_ulangan)),
        "f1_sd": float(np.std(f1_ulangan, ddof=1)),
        "model": {
            "akurasi": ci_acc,
            "f1_macro": ci_f1,
        },
        "baseline": {
            "akurasi": ci_acc_base,
            "f1_macro": ci_f1_base,
        },
        "mcnemar": {
            "b_model_benar_baseline_salah": b,
            "c_model_salah_baseline_benar": c,
            "p_value": mcnemar_exact(b, c),
        },
    }

    print("=" * 78)
    print("STATISTIK KLASIFIKASI - REPEATED STRATIFIED 5-FOLD (5 x 5)")
    print("=" * 78)
    print(f"Dataset          : {data.name} ({len(y)} baris, {len(set(y))} kelas)")
    print(
        "Akurasi/ulangan  : "
        f"{hasil['akurasi_rata'] * 100:.1f}% +/- {hasil['akurasi_sd'] * 100:.1f}%"
    )
    print(f"F1-macro/ulangan : {hasil['f1_rata']:.3f} +/- {hasil['f1_sd']:.3f}")
    print("Prediksi gabungan (majority vote 5 ulangan):")
    print(
        f"  Model penuh    : akurasi {ci_acc['estimate'] * 100:.1f}% "
        f"(CI95% {ci_acc['lo'] * 100:.1f}-{ci_acc['hi'] * 100:.1f}%), "
        f"F1-macro {ci_f1['estimate']:.3f} "
        f"(CI95% {ci_f1['lo']:.3f}-{ci_f1['hi']:.3f})"
    )
    print(
        f"  Baseline kata  : akurasi {ci_acc_base['estimate'] * 100:.1f}% "
        f"(CI95% {ci_acc_base['lo'] * 100:.1f}-{ci_acc_base['hi'] * 100:.1f}%), "
        f"F1-macro {ci_f1_base['estimate']:.3f} "
        f"(CI95% {ci_f1_base['lo']:.3f}-{ci_f1_base['hi']:.3f})"
    )
    print(f"  McNemar eksak  : b={b}, c={c}, p={hasil['mcnemar']['p_value']:.6f}")
    print(
        "  Catatan        : CI bootstrap adalah perkiraan variabilitas sampel; "
        "prediksi out-of-fold tidak independen penuh."
    )
    print()
    return hasil


# --------------------------------------------------------------------------- #
# Evaluasi retrieval
# --------------------------------------------------------------------------- #
def _muat_baris_benchmark() -> list[dict]:
    path = settings.DATASET_DIR / "retrieval_benchmark_v1.jsonl"
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def jalankan_retrieval() -> dict:
    dataset = settings.DATASET_DIR / "retrieval_benchmark_v1.jsonl"
    if not dataset.exists():
        print(f"[LEWAT] Benchmark retrieval tidak ada: {dataset}")
        return {}
    if not settings.INDEX_PATH.exists():
        print(
            f"[LEWAT] Index retrieval belum dibangun ({settings.INDEX_PATH}); "
            "jalankan: python -m onprem_ai ingest"
        )
        return {}
    try:
        from onprem_ai.rag.acl import TANPA_ACL_EVAL
        from onprem_ai.rag.retrieval import jawab, retrieve

        # Pemanasan agar pemuatan model/index tidak masuk ke statistik latensi.
        retrieve("Apa isi dokumen?", k=5, user_tier=TANPA_ACL_EVAL)
        jawab("Apa isi dokumen?", user_tier=TANPA_ACL_EVAL)
    except Exception as exc:  # pragma: no cover - bergantung lingkungan
        print(f"[LEWAT] Retrieval tidak dapat dijalankan: {exc!r}")
        return {}

    rows = _muat_baris_benchmark()
    k = 5
    answerable = [r for r in rows if r["answerable"]]
    out_of_scope = [r for r in rows if not r["answerable"]]

    hit1, hit5, mrr, source_recall, recall_jawab = [], [], [], [], []
    abstain = []
    latensi_ms: list[float] = []
    for row in rows:
        ranked = retrieve(row["question"], k=k, user_tier=TANPA_ACL_EVAL)
        ranked_sources = [item["chunk"]["source"] for item in ranked]
        mulai = time.perf_counter()
        answer = jawab(row["question"], user_tier=TANPA_ACL_EVAL)
        latensi_ms.append((time.perf_counter() - mulai) * 1000.0)
        accepted = bool(answer.get("sitasi"))
        gold = set(row["gold_sources"])
        if row["answerable"]:
            hit_ranks = [
                i + 1 for i, source in enumerate(ranked_sources) if source in gold
            ]
            first = min(hit_ranks) if hit_ranks else None
            hit1.append(float(first is not None and first <= 1))
            hit5.append(float(first is not None and first <= k))
            mrr.append(1.0 / first if first else 0.0)
            source_recall.append(len(gold.intersection(ranked_sources)) / len(gold))
            recall_jawab.append(float(accepted))
        else:
            abstain.append(float(not accepted))

    def _biner(nilai: list[float]) -> dict[str, float]:
        sukses = int(round(sum(nilai)))
        return wilson_interval(sukses, len(nilai))

    hasil = {
        "jumlah_pertanyaan": len(rows),
        "answerable": len(answerable),
        "out_of_scope": len(out_of_scope),
        "metrik_biner": {
            "hit1": _biner(hit1),
            "hit5": _biner(hit5),
            "answerable_recall": _biner(recall_jawab),
            "abstention_precision": _biner(abstain),
        },
        "metrik_kontinu": {
            "mrr": bootstrap_ci_rata_rata(mrr),
            "source_recall5": bootstrap_ci_rata_rata(source_recall),
        },
        "latensi_ms": ringkasan_latensi(latensi_ms),
        "latensi_ms_answerable": ringkasan_latensi(
            [latensi_ms[i] for i, r in enumerate(rows) if r["answerable"]]
        ),
        "latensi_ms_out_of_scope": ringkasan_latensi(
            [latensi_ms[i] for i, r in enumerate(rows) if not r["answerable"]]
        ),
    }

    print("=" * 78)
    print("STATISTIK RETRIEVAL - BENCHMARK v1 (INTERVAL WILSON 95%)")
    print("=" * 78)
    print(
        f"Benchmark        : {len(rows)} pertanyaan "
        f"({len(answerable)} answerable, {len(out_of_scope)} out-of-scope)"
    )
    for nama, label in [
        ("hit1", "Hit@1"),
        ("hit5", "Hit@5"),
        ("answerable_recall", "Answerable recall"),
        ("abstention_precision", "Abstention precision"),
    ]:
        m = hasil["metrik_biner"][nama]
        print(
            f"{label:20s}: {m['estimate'] * 100:5.1f}% "
            f"(CI95% {m['lo'] * 100:5.1f}-{m['hi'] * 100:5.1f}%)"
        )
    mrr_ci = hasil["metrik_kontinu"]["mrr"]
    sr_ci = hasil["metrik_kontinu"]["source_recall5"]
    print(
        f"MRR                 : {mrr_ci['estimate']:.3f} "
        f"(bootstrap CI95% {mrr_ci['lo']:.3f}-{mrr_ci['hi']:.3f})"
    )
    print(
        f"Source recall@5     : {sr_ci['estimate'] * 100:.1f}% "
        f"(bootstrap CI95% {sr_ci['lo'] * 100:.1f}-{sr_ci['hi'] * 100:.1f}%)"
    )
    lat = hasil["latensi_ms"]
    print(
        "Latensi jawab()     : "
        f"mean {lat['mean']:.1f} ms, median {lat['median']:.1f} ms, "
        f"p95 {lat['p95']:.1f} ms (n={lat['n']})"
    )
    print(
        "Catatan             : latensi in-process di mesin pengembang; "
        "bukan benchmark beban/produksi. Out-of-scope n=10 sehingga CI lebar."
    )
    print()
    return hasil


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        metavar="PATH",
        help="Simpan hasil statistik ke berkas JSON (opsional)",
    )
    args = parser.parse_args(argv)

    hasil = {
        "klasifikasi": jalankan_klasifikasi(),
        "retrieval": jalankan_retrieval(),
    }
    if args.json:
        tujuan = Path(args.json)
        tujuan.parent.mkdir(parents=True, exist_ok=True)
        tujuan.write_text(
            json.dumps(hasil, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"Hasil JSON disimpan ke: {tujuan}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
