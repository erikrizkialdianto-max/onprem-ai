"""
Hash password: scrypt dari pustaka standar (tanpa dependensi tambahan).

Format tersimpan: scrypt$n$r$p$salt_b64$hash_b64
Parameter mengikuti rekomendasi OWASP untuk scrypt (N=2^14, r=8, p=1).
"""

import base64
import hashlib
import hmac
import secrets

N = 2**14
R = 8
P = 1
DKLEN = 32
SALT_BYTES = 16


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def hash_password(password):
    salt = secrets.token_bytes(SALT_BYTES)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=DKLEN)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(dk)}"


def verifikasi(password, tersimpan):
    """Perbandingan waktu-konstan. False untuk format rusak, bukan exception."""
    try:
        skema, n, r, p, salt_b64, hash_b64 = tersimpan.split("$")
        if skema != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        harap = base64.b64decode(hash_b64)
        dapat = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(harap),
            maxmem=64 * 1024 * 1024,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dapat, harap)


def perlu_rehash(tersimpan):
    """True kalau parameter hash lama (lebih lemah) dari parameter sekarang."""
    try:
        _, n, r, p, _, _ = tersimpan.split("$")
        return (int(n), int(r), int(p)) != (N, R, P)
    except (ValueError, TypeError):
        return True
