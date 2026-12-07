"""Akses data PostgreSQL. Semua SQL aplikasi ada di sini, bukan di route."""

from datetime import datetime

from onprem_ai.db.connection import koneksi

# --- Dokumen & ACL ---------------------------------------------------------


def dokumen_tier():
    """Peta source_file -> access_tier. Sumber kebenaran ACL saat runtime."""
    with koneksi() as conn:
        baris = conn.execute(
            "SELECT source_file, access_tier FROM document ORDER BY source_file"
        ).fetchall()
    return {b["source_file"]: b["access_tier"] for b in baris}


def daftar_dokumen(tier_diizinkan):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT source_file, title, access_tier, owner, classification,
                   valid_until, updated_at
            FROM document
            WHERE access_tier = ANY(%s)
            ORDER BY access_tier, source_file
            """,
            (list(tier_diizinkan),),
        ).fetchall()


def simpan_dokumen(
    source_file, title, access_tier, owner, classification, valid_until=None
):
    with koneksi() as conn:
        conn.execute(
            """
            INSERT INTO document
                (source_file, title, access_tier, owner, classification, valid_until)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (source_file) DO UPDATE SET
                title = EXCLUDED.title,
                access_tier = EXCLUDED.access_tier,
                owner = EXCLUDED.owner,
                classification = EXCLUDED.classification,
                valid_until = EXCLUDED.valid_until,
                updated_at = now()
            """,
            (source_file, title, access_tier, owner, classification, valid_until),
        )


# --- Pengguna --------------------------------------------------------------


def buat_user(email, password_hash, role):
    with koneksi() as conn:
        return conn.execute(
            """
            INSERT INTO app_user (email, password_hash, role)
            VALUES (%s, %s, %s)
            RETURNING id, email, role, is_active, created_at
            """,
            (email.lower(), password_hash, role),
        ).fetchone()


def ambil_user(email):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, email, password_hash, role, is_active, created_at
            FROM app_user WHERE email = %s
            """,
            (email.lower(),),
        ).fetchone()


def daftar_user():
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, email, role, is_active, created_at
            FROM app_user ORDER BY id
            """
        ).fetchall()


def set_aktif(email, aktif):
    with koneksi() as conn:
        return conn.execute(
            "UPDATE app_user SET is_active = %s WHERE email = %s "
            "RETURNING id, email, role, is_active",
            (aktif, email.lower()),
        ).fetchone()


def ganti_password(email, password_hash):
    with koneksi() as conn:
        return conn.execute(
            "UPDATE app_user SET password_hash = %s WHERE email = %s "
            "RETURNING id, email, role",
            (password_hash, email.lower()),
        ).fetchone()


# --- Sesi ------------------------------------------------------------------


def buat_sesi(user_id, token_hash, expires_at, ip=None, user_agent=None):
    with koneksi() as conn:
        return conn.execute(
            """
            INSERT INTO user_session (user_id, token_hash, expires_at, ip, user_agent)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, expires_at
            """,
            (user_id, token_hash, expires_at, ip, user_agent),
        ).fetchone()


def sesi_aktif(token_hash):
    """Sesi yang belum kedaluwarsa, belum dicabut, dan user-nya masih aktif."""
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT u.id, u.email, u.role, s.expires_at
            FROM user_session s
            JOIN app_user u ON u.id = s.user_id
            WHERE s.token_hash = %s
              AND s.revoked_at IS NULL
              AND s.expires_at > now()
              AND u.is_active
            """,
            (token_hash,),
        ).fetchone()


def cabut_sesi(token_hash):
    with koneksi() as conn:
        return conn.execute(
            "UPDATE user_session SET revoked_at = now() "
            "WHERE token_hash = %s AND revoked_at IS NULL",
            (token_hash,),
        ).rowcount


def cabut_semua_sesi(user_id):
    with koneksi() as conn:
        return conn.execute(
            "UPDATE user_session SET revoked_at = now() "
            "WHERE user_id = %s AND revoked_at IS NULL",
            (user_id,),
        ).rowcount


# --- Audit -----------------------------------------------------------------


def catat_audit(
    question,
    outcome,
    *,
    user_email=None,
    role=None,
    reason=None,
    sources=None,
    top_score=None,
    latency_ms=None,
    channel="api",
):
    with koneksi() as conn:
        conn.execute(
            """
            INSERT INTO audit_event
                (user_email, role, question, outcome, reason, sources,
                 top_score, latency_ms, channel)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user_email,
                role,
                question[:2000],
                outcome,
                reason,
                list(sources or []),
                top_score,
                latency_ms,
                channel,
            ),
        )


def audit_terakhir(batas=20):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT ts, user_email, role, question, outcome, reason,
                   sources, top_score, latency_ms
            FROM audit_event ORDER BY id DESC LIMIT %s
            """,
            (batas,),
        ).fetchall()


def hapus_audit_lama(sebelum: datetime):
    with koneksi() as conn:
        return conn.execute(
            "DELETE FROM audit_event WHERE ts < %s", (sebelum,)
        ).rowcount
