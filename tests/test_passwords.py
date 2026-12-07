"""Uji hash password: format, verifikasi, dan penolakan input rusak."""

import pytest

from onprem_ai.auth import passwords


def test_hash_dan_verifikasi():
    h = passwords.hash_password("kalimat-rahasia-panjang")
    assert h.startswith("scrypt$")
    assert passwords.verifikasi("kalimat-rahasia-panjang", h) is True


def test_password_salah_ditolak():
    h = passwords.hash_password("kalimat-rahasia-panjang")
    assert passwords.verifikasi("kalimat-rahasia-pendek", h) is False


def test_salt_berbeda_setiap_hash():
    a = passwords.hash_password("sama-sama-sama")
    b = passwords.hash_password("sama-sama-sama")
    assert a != b
    assert passwords.verifikasi("sama-sama-sama", a)
    assert passwords.verifikasi("sama-sama-sama", b)


@pytest.mark.parametrize(
    "rusak",
    ["", "bukan-hash", "scrypt$16384$8$1$hanya-salt", "argon2$x$y$z$a$b"],
)
def test_format_rusak_tidak_melempar(rusak):
    assert passwords.verifikasi("apa saja", rusak) is False


def test_perlu_rehash_untuk_parameter_lama():
    h = passwords.hash_password("kalimat-rahasia-panjang")
    assert passwords.perlu_rehash(h) is False
    # N terlalu kecil -> harus di-hash ulang
    lemah = h.replace("$16384$", "$1024$", 1)
    assert passwords.perlu_rehash(lemah) is True
