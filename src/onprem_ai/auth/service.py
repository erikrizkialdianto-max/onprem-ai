"""
Autentikasi: pembuatan user, login, sesi bearer token, dan pemetaan role -> tier.

Token dikirim ke klien sekali; yang disimpan di database hanya SHA-256-nya.
Kalau database bocor, token mentah tidak bisa dipakai ulang.
"""

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta

from onprem_ai import settings
from onprem_ai.auth import passwords
from onprem_ai.db import repository as repo
from onprem_ai.rag import acl

ROLE_SAH = ("public", "restricted", "approver", "admin")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(ValueError):
    """Kesalahan yang aman ditampilkan ke klien (tanpa detail internal)."""


def tier_dari_role(role):
    """admin dan restricted sama-sama boleh melihat dokumen restricted."""
    return acl.PUBLIC if role == "public" else acl.RESTRICTED


def _hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validasi_password(password):
    if len(password) < settings.MIN_PASSWORD_LENGTH:
        raise AuthError(f"Password minimal {settings.MIN_PASSWORD_LENGTH} karakter.")
    if password.lower() in {
        "password123",
        "password1234",
        "qwerty12345",
        "12345678910",
    }:
        raise AuthError("Password terlalu mudah ditebak.")


def buat_user(email, password, role, tenant_id="default"):
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("Format email tidak valid.")
    if role not in ROLE_SAH:
        raise AuthError(f"Role harus salah satu dari: {', '.join(ROLE_SAH)}")
    try:
        acl.validasi_tenant(tenant_id)
    except ValueError as exc:
        raise AuthError(str(exc)) from exc
    validasi_password(password)
    try:
        return repo.buat_user(email, passwords.hash_password(password), role, tenant_id)
    except Exception as exc:  # unique violation
        if "app_user_email_key" in str(exc) or "duplicate key" in str(exc):
            raise AuthError("Email sudah terdaftar.") from exc
        raise


def login(email, password, ip=None, user_agent=None):
    user = repo.ambil_user((email or "").strip().lower())
    # Selalu jalankan verifikasi, walaupun user tidak ada, supaya waktu respons
    # tidak membocorkan email mana yang terdaftar.
    hash_palsu = passwords.hash_password("pengisi-waktu") if not user else None
    tersimpan = user["password_hash"] if user else hash_palsu
    cocok = passwords.verifikasi(password or "", tersimpan)

    if not user or not cocok or not user["is_active"]:
        return None

    if passwords.perlu_rehash(user["password_hash"]):
        repo.ganti_password(user["email"], passwords.hash_password(password))

    token = secrets.token_urlsafe(32)
    kedaluwarsa = datetime.now(UTC) + timedelta(hours=settings.SESSION_TTL_HOURS)
    repo.buat_sesi(
        user["id"],
        _hash_token(token),
        kedaluwarsa,
        ip=ip,
        user_agent=user_agent,
        tenant_id=user["tenant_id"],
    )
    return {
        "token": token,
        "expires_at": kedaluwarsa.isoformat(timespec="seconds"),
        "user": {
            "email": user["email"],
            "role": user["role"],
            "tenant_id": user["tenant_id"],
        },
    }


def user_dari_token(token):
    if not token:
        return None
    sesi = repo.sesi_aktif(_hash_token(token))
    if not sesi:
        return None
    return {
        "id": sesi["id"],
        "email": sesi["email"],
        "role": sesi["role"],
        "tenant_id": sesi["tenant_id"],
        "tier": tier_dari_role(sesi["role"]),
        "expires_at": sesi["expires_at"],
    }


def logout(token):
    return repo.cabut_sesi(_hash_token(token)) if token else 0
