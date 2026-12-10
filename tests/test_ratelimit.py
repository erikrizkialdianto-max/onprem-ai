"""Uji token bucket pembatas laju (tanpa jaringan/DB)."""

import pytest

from onprem_ai.ratelimit import TokenBucket


def test_burst_diizinkan_lalu_habis():
    b = TokenBucket(rate_per_menit=60, burst=3)
    assert b.izinkan("a", sekarang=0)[0] is True
    assert b.izinkan("a", sekarang=0)[0] is True
    assert b.izinkan("a", sekarang=0)[0] is True
    diizinkan, tunggu = b.izinkan("a", sekarang=0)
    assert diizinkan is False
    assert tunggu == pytest.approx(1.0)


def test_isi_kembali_setelah_waktu_berjalan():
    b = TokenBucket(rate_per_menit=60, burst=1)  # 1 token/detik
    assert b.izinkan("a", sekarang=0)[0] is True
    assert b.izinkan("a", sekarang=0)[0] is False
    assert b.izinkan("a", sekarang=1.0)[0] is True


def test_kunci_berbeda_tidak_saling_memengaruhi():
    b = TokenBucket(rate_per_menit=60, burst=1)
    assert b.izinkan("a", sekarang=0)[0] is True
    assert b.izinkan("b", sekarang=0)[0] is True
    assert b.izinkan("a", sekarang=0)[0] is False


def test_parameter_tidak_valid_ditolak():
    with pytest.raises(ValueError):
        TokenBucket(rate_per_menit=0, burst=1)
    with pytest.raises(ValueError):
        TokenBucket(rate_per_menit=60, burst=0)


def test_reset_mengosongkan_state():
    b = TokenBucket(rate_per_menit=60, burst=1)
    assert b.izinkan("a", sekarang=0)[0] is True
    assert b.izinkan("a", sekarang=0)[0] is False
    b.reset()
    assert b.izinkan("a", sekarang=0)[0] is True
