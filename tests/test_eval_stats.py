"""Uji fungsi statistik murni untuk scripts/eval_stats.py (tanpa DB/jaringan)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import eval_stats  # noqa: E402


def test_mayoritas_mengambil_modus_dan_menstabilkan_seri():
    votes = [["a", "a", "b"], ["b", "b", "a"], ["x", "x", "x"]]
    assert eval_stats.mayoritas(votes) == ["a", "b", "x"]


def test_mcnemar_eksak_nilai_diketahui_dan_simetris():
    # b=1, c=9: 2 * (C(10,0) + C(10,1)) / 2^10 = 22/1024
    assert eval_stats.mcnemar_exact(1, 9) == pytest.approx(22 / 1024)
    assert eval_stats.mcnemar_exact(9, 1) == pytest.approx(22 / 1024)
    assert eval_stats.mcnemar_exact(5, 5) == pytest.approx(1.0)
    assert eval_stats.mcnemar_exact(0, 0) == 1.0
    with pytest.raises(ValueError):
        eval_stats.mcnemar_exact(-1, 2)


def test_bootstrap_ci_akurasi_mengurung_estimasi():
    y_true = ["a", "a", "b", "b", "c", "c"] * 5
    y_pred = ["a", "b", "b", "b", "c", "a"] * 5
    ci = eval_stats.bootstrap_ci_metrik(
        y_true, y_pred, eval_stats._akurasi, n_boot=300, seed=7
    )
    assert ci["estimate"] == pytest.approx(
        sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true)
    )
    assert 0.0 <= ci["lo"] <= ci["estimate"] <= ci["hi"] <= 1.0


def test_bootstrap_ci_rata_rata_mengurung_estimasi():
    y_true = ["a", "a", "b", "b", "a", "b"]
    y_pred = ["a", "b", "b", "b", "a", "a"]
    ci = eval_stats.bootstrap_ci_metrik(
        y_true, y_pred, eval_stats._f1_macro, n_boot=200, seed=11
    )
    assert 0.0 <= ci["lo"] <= ci["estimate"] <= ci["hi"] <= 1.0
    with pytest.raises(ValueError):
        eval_stats.bootstrap_ci_metrik([], [], eval_stats._akurasi)
    rata = eval_stats.bootstrap_ci_rata_rata([1, 2, 3, 4, 5], n_boot=200, seed=11)
    assert rata["lo"] <= rata["estimate"] <= rata["hi"]
    with pytest.raises(ValueError):
        eval_stats.bootstrap_ci_rata_rata([])


def test_ringkasan_latensi():
    hasil = eval_stats.ringkasan_latensi([1, 2, 3, 4, 100])
    assert hasil["n"] == 5
    assert hasil["mean"] == pytest.approx(22.0)
    assert hasil["median"] == pytest.approx(3.0)
    assert hasil["p95"] == pytest.approx(80.8)
    assert hasil["min"] == 1.0
    assert hasil["max"] == 100.0
    with pytest.raises(ValueError):
        eval_stats.ringkasan_latensi([])


def test_wilson_interval_menjaga_batas_proporsi():
    semua = eval_stats.wilson_interval(10, 10)
    assert semua["estimate"] == 1.0
    assert semua["lo"] < 1.0
    assert semua["hi"] == pytest.approx(1.0)
    nol = eval_stats.wilson_interval(0, 10)
    assert nol["lo"] == 0.0
    assert nol["hi"] > 0.0
    tengah = eval_stats.wilson_interval(46, 56)
    assert 0.0 < tengah["lo"] < tengah["estimate"] < tengah["hi"] < 1.0
    with pytest.raises(ValueError):
        eval_stats.wilson_interval(5, 0)
