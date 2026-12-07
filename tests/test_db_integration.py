"""
Uji integrasi PostgreSQL: user, sesi, dan audit.

Dilewati otomatis kalau DATABASE_URL kosong atau database tidak bisa dihubungi.
Jalankan:  python -m pytest -m integration -v
"""

import uuid

import pytest

from onprem_ai import settings
from onprem_ai.auth import service
from onprem_ai.db import connection, repository

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def butuh_database():
    if not settings.DATABASE_URL or not connection.sehat():
        pytest.skip(
            f"PostgreSQL tidak tersedia ({settings.DATABASE_URL or 'DATABASE_URL kosong'})"
        )


@pytest.fixture
def akun():
    email = f"uji-{uuid.uuid4().hex[:10]}@onprem.local"
    user = service.buat_user(email, "kalimat-panjang-sekali", "public")
    yield email, user
    with connection.koneksi() as conn:
        conn.execute("DELETE FROM app_user WHERE email = %s", (email,))


def test_sesi_login_dan_logout(akun):
    email, _ = akun
    sesi = service.login(email, "kalimat-panjang-sekali")
    assert sesi and sesi["token"]

    user = service.user_dari_token(sesi["token"])
    assert user["email"] == email
    assert user["tier"] == "public"

    assert service.logout(sesi["token"]) == 1
    assert service.user_dari_token(sesi["token"]) is None


def test_login_password_salah(akun):
    email, _ = akun
    assert service.login(email, "password-yang-salah") is None


def test_sesi_kedaluwarsa_tidak_dipakai(akun):
    email, _ = akun
    sesi = service.login(email, "kalimat-panjang-sekali")
    with connection.koneksi() as conn:
        conn.execute(
            "UPDATE user_session SET expires_at = now() - interval '1 minute' "
            "WHERE token_hash = encode(sha256(%s::bytea), 'hex')",
            (sesi["token"],),
        )
    assert service.user_dari_token(sesi["token"]) is None


def test_audit_tersimpan_dan_terbaca():
    repository.catat_audit(
        "pertanyaan uji otomatis",
        "not_found",
        user_email="uji@onprem.local",
        role="public",
        reason="uji",
        sources=["produk.md"],
        top_score=0.5,
        latency_ms=12,
    )
    baris = repository.audit_terakhir(5)
    assert baris and baris[0]["question"] == "pertanyaan uji otomatis"
    assert baris[0]["sources"] == ["produk.md"]
