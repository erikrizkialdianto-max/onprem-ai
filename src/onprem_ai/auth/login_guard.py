"""
Penjaga login: IP klien dan batas kegagalan login dua dimensi.

Dipindah dari api/server.py supaya keputusan auth berada di layer auth;
server hanya meneruskan. `server._ip_klien`/`server._login_diizinkan`
tetap tersedia sebagai alias. Hitungan kegagalan ada di PostgreSQL
(repository.login_failure), bukan memori proses.
"""

from onprem_ai import settings
from onprem_ai.db import repository


def ip_klien(request):
    """IP klien untuk rate limit login.

    X-Forwarded-For hanya dipercaya bila TRUST_PROXY_HEADERS aktif (API di
    belakang reverse proxy yang menimpanya); selain itu header itu mudah
    dipalsukan klien untuk menghindari batas per-IP.
    """
    if settings.TRUST_PROXY_HEADERS:
        xff = request.headers.get("x-forwarded-for", "")
        if xff.strip():
            return xff.split(",")[0].strip()
        x_real = request.headers.get("x-real-ip", "")
        if x_real.strip():
            return x_real.strip()
    return request.client.host if request.client else "?"


def login_diizinkan(ip, email=None):
    """Batasi hanya percobaan GAGAL; login sukses tidak menghabiskan kuota.

    Dua dimensi: per IP dan per akun (email ternormalisasi di-hash di
    repository). Bertahan setelah restart dan sama di semua worker karena
    hitungannya di database.
    """
    jendela = settings.LOGIN_JENDELA_DETIK
    if repository.jumlah_gagal_login(ip, jendela) >= settings.LOGIN_MAX_GAGAL_PER_IP:
        return False
    if email:
        return (
            repository.jumlah_gagal_login(None, jendela, email=email)
            < settings.LOGIN_MAX_GAGAL_PER_AKUN
        )
    return True
