"""Uji rate-limit login dua dimensi, IP klien, dan manajemen sesi (tanpa DB)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient  # noqa: I001 - urutan dirapikan ruff

from onprem_ai import maintenance, settings
from onprem_ai.api import server
from onprem_ai.db import repository

# --- Hash email untuk dimensi per-akun --------------------------------------


def test_hash_email_dinormalisasi():
    assert repository._hash_email_gagal(" Staf@Contoh.LOCAL ") == (
        repository._hash_email_gagal("staf@contoh.local")
    )
    assert repository._hash_email_gagal("a@b.co") != repository._hash_email_gagal(
        "c@d.co"
    )


@pytest.mark.parametrize("email", [None, "", "   "])
def test_hash_email_kosong_adalah_none(email):
    assert repository._hash_email_gagal(email) is None


# --- IP klien ---------------------------------------------------------------


class _Req:
    def __init__(self, headers=None, host="203.0.113.9"):
        self.headers = headers or {}
        self.client = type("C", (), {"host": host})()


def test_ip_klien_tanpa_proxy_mengabaikan_xff(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)
    req = _Req({"x-forwarded-for": "1.2.3.4"})
    assert server._ip_klien(req) == "203.0.113.9"


def test_ip_klien_dengan_proxy_memakai_xff_pertama(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    req = _Req({"x-forwarded-for": "1.2.3.4, 10.0.0.1"})
    assert server._ip_klien(req) == "1.2.3.4"


def test_ip_klien_proxy_fallback_x_real_ip(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    req = _Req({"x-real-ip": "5.6.7.8"})
    assert server._ip_klien(req) == "5.6.7.8"


# --- _login_diizinkan dua dimensi -------------------------------------------


def _pasang_hitungan(monkeypatch, per_ip, per_akun):
    def jumlah(ip, jendela, email=None):
        if email is not None:
            return per_akun
        return per_ip

    monkeypatch.setattr(server.repository, "jumlah_gagal_login", jumlah)


def test_login_ditolak_bila_ip_penuh(monkeypatch):
    _pasang_hitungan(monkeypatch, per_ip=server.BATAS_LOGIN, per_akun=0)
    assert server._login_diizinkan("1.1.1.1", "a@b.co") is False


def test_login_ditolak_bila_akun_penuh_walau_ip_baru(monkeypatch):
    _pasang_hitungan(monkeypatch, per_ip=0, per_akun=server.BATAS_LOGIN_AKUN)
    assert server._login_diizinkan("2.2.2.2", "korban@contoh.local") is False


def test_login_diizinkan_bila_kedua_dimensi_di_bawah_batas(monkeypatch):
    _pasang_hitungan(monkeypatch, per_ip=1, per_akun=1)
    assert server._login_diizinkan("1.1.1.1", "a@b.co") is True


# --- Endpoint sesi ----------------------------------------------------------


@pytest.fixture
def klien_sesi(monkeypatch):
    user = {
        "id": 7,
        "email": "staf@contoh.local",
        "role": "restricted",
        "tenant_id": "default",
        "tier": "restricted",
        "expires_at": None,
    }
    server.app.dependency_overrides[server.pengguna_sekarang] = lambda: user
    monkeypatch.setattr(server.auth, "_hash_token", lambda t: f"hash-{t}")
    yield TestClient(server.app, raise_server_exceptions=False)
    server.app.dependency_overrides.pop(server.pengguna_sekarang, None)


def test_daftar_sesi_tandai_sesi_ini_tanpa_bocor_hash(klien_sesi, monkeypatch):
    sekarang = datetime.now(UTC)
    baris = [
        {
            "id": 11,
            "created_at": sekarang,
            "expires_at": sekarang + timedelta(hours=1),
            "ip": "127.0.0.1",
            "user_agent": "pytest",
            "tenant_id": "default",
            "token_hash": "hash-token-ini",
        },
        {
            "id": 12,
            "created_at": sekarang,
            "expires_at": sekarang + timedelta(hours=2),
            "ip": "127.0.0.2",
            "user_agent": "pytest-lain",
            "tenant_id": "default",
            "token_hash": "hash-token-lain",
        },
    ]
    monkeypatch.setattr(
        server.repository, "daftar_sesi_aktif", lambda uid, *a, **k: baris
    )
    resp = klien_sesi.get(
        "/auth/sessions", headers={"Authorization": "Bearer token-ini"}
    )
    assert resp.status_code == 200
    sesi = resp.json()["sesi"]
    assert [s["sesi_ini"] for s in sesi] == [True, False]
    assert "hash-token-ini" not in resp.text
    assert "token_hash" not in resp.text


def test_cabut_sesi_milik_sendiri(klien_sesi, monkeypatch):
    tangkapan = {}

    def cabut(user_id, session_id):
        tangkapan["nilai"] = (user_id, session_id)
        return 1

    monkeypatch.setattr(server.repository, "cabut_sesi_pengguna", cabut)
    resp = klien_sesi.delete(
        "/auth/sessions/11", headers={"Authorization": "Bearer token-ini"}
    )
    assert resp.status_code == 200
    assert tangkapan["nilai"] == (7, 11)


def test_cabut_sesi_bukan_milik_adalah_404_generik(klien_sesi, monkeypatch):
    monkeypatch.setattr(server.repository, "cabut_sesi_pengguna", lambda u, s: 0)
    resp = klien_sesi.delete(
        "/auth/sessions/99", headers={"Authorization": "Bearer token-ini"}
    )
    assert resp.status_code == 404


# --- Maintenance sesi --------------------------------------------------------


def test_maintenance_sesi_tolak_retensi_nol():
    with pytest.raises(ValueError):
        maintenance.bersihkan_sesi(0)


def test_maintenance_sesi_mendelegasikan_ke_repository(monkeypatch):
    tangkapan = {}

    def palsu(umur_hari=30, *, apply=False):
        tangkapan["nilai"] = (umur_hari, apply)
        return {"kandidat": 3, "terhapus": 0, "diterapkan": False}

    monkeypatch.setattr(repository, "bersihkan_sesi_usang", palsu)
    hasil = maintenance.bersihkan_sesi(14, apply=False)
    assert tangkapan["nilai"] == (14, False)
    assert hasil["kandidat"] == 3 and hasil["hari"] == 14
