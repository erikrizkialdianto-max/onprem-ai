"""Uji pemetaan role -> tier dan aturan password akun."""

import pytest

from onprem_ai import settings
from onprem_ai.auth import service


@pytest.mark.parametrize(
    "role,tier",
    [("public", "public"), ("restricted", "restricted"), ("admin", "restricted")],
)
def test_tier_dari_role(role, tier):
    assert service.tier_dari_role(role) == tier


def test_password_pendek_ditolak():
    with pytest.raises(service.AuthError):
        service.validasi_password("pendek")


def test_password_umum_ditolak():
    with pytest.raises(service.AuthError):
        service.validasi_password("password123")


def test_password_panjang_diterima():
    service.validasi_password("kalimat-yang-cukup-panjang")


def test_batas_minimal_mengikuti_konfigurasi():
    pas = "x" * settings.MIN_PASSWORD_LENGTH
    service.validasi_password(pas)
    with pytest.raises(service.AuthError):
        service.validasi_password("x" * (settings.MIN_PASSWORD_LENGTH - 1))


def test_email_tidak_valid_ditolak_sebelum_menyentuh_database():
    with pytest.raises(service.AuthError):
        service.buat_user("bukan-email", "kalimat-panjang-sekali", "public")


def test_role_tidak_dikenal_ditolak():
    with pytest.raises(service.AuthError):
        service.buat_user("a@b.co", "kalimat-panjang-sekali", "superuser")
