"""Uji token bucket pembatas laju (tanpa jaringan/DB)."""

from contextlib import contextmanager

import pytest

from onprem_ai.ratelimit import PostgresTokenBucket, TokenBucket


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


class _Kursor:
    def __init__(self, baris=None, rowcount=1):
        self._baris = baris
        self.rowcount = rowcount

    def fetchone(self):
        return self._baris


class _KoneksiPalsu:
    """Tiruan mini PostgreSQL untuk tabel rate_limit_bucket."""

    def __init__(self, state, jam):
        self.state = state
        self.jam = jam

    def execute(self, sql, params=None):
        s = " ".join(sql.split()).lower()
        if s.startswith("insert into rate_limit_bucket"):
            kunci, token = params
            self.state.setdefault(kunci, {"token": token, "t": self.jam[0]})
            return _Kursor()
        if s.startswith("select token"):
            (kunci,) = params
            baris = self.state[kunci]
            return _Kursor({"token": baris["token"], "detik": self.jam[0] - baris["t"]})
        if s.startswith("update rate_limit_bucket"):
            token, kunci = params
            self.state[kunci] = {"token": token, "t": self.jam[0]}
            return _Kursor()
        if s.startswith("delete from rate_limit_bucket"):
            jumlah = len(self.state)
            self.state.clear()
            return _Kursor(rowcount=jumlah)
        raise AssertionError(f"SQL tidak dikenal: {sql}")


def _pasang_db_palsu(monkeypatch, state, jam):
    @contextmanager
    def koneksi_palsu():
        yield _KoneksiPalsu(state, jam)

    monkeypatch.setattr("onprem_ai.db.connection.koneksi", koneksi_palsu)


def test_postgres_bucket_berbagi_state_lintas_instance(monkeypatch):
    state, jam = {}, [1000.0]
    _pasang_db_palsu(monkeypatch, state, jam)

    worker_a = PostgresTokenBucket(rate_per_menit=60, burst=2)
    worker_b = PostgresTokenBucket(rate_per_menit=60, burst=2)

    assert worker_a.izinkan("agen")[0] is True
    assert worker_b.izinkan("agen")[0] is True  # kuota dipakai bersama
    diizinkan, tunggu = worker_a.izinkan("agen")
    assert diizinkan is False
    assert tunggu == pytest.approx(1.0)


def test_postgres_bucket_mengisi_ulang_berdasarkan_waktu(monkeypatch):
    state, jam = {}, [1000.0]
    _pasang_db_palsu(monkeypatch, state, jam)

    b = PostgresTokenBucket(rate_per_menit=60, burst=1)
    assert b.izinkan("a")[0] is True
    assert b.izinkan("a")[0] is False

    jam[0] += 1.0  # satu detik = satu token pada 60/menit
    assert b.izinkan("a")[0] is True


def test_postgres_bucket_reset_menghapus_semua(monkeypatch):
    state, jam = {}, [1000.0]
    _pasang_db_palsu(monkeypatch, state, jam)

    b = PostgresTokenBucket(rate_per_menit=60, burst=1)
    assert b.izinkan("a")[0] is True
    assert b.izinkan("a")[0] is False
    b.reset()
    assert state == {}
    assert b.izinkan("a")[0] is True
