"""Akses data PostgreSQL. Semua SQL aplikasi ada di sini, bukan di route."""

import hashlib
from datetime import datetime

from psycopg.types.json import Jsonb

from onprem_ai.compliance import approval
from onprem_ai.db.connection import koneksi
from onprem_ai.settings import DEFAULT_TENANT

# --- Dokumen & ACL ---------------------------------------------------------


def dokumen_tier(tenant_id=DEFAULT_TENANT):
    """Peta source_file -> access_tier. Sumber kebenaran ACL saat runtime.

    Hanya mengembalikan dokumen yang sesuai tenant_id.
    """
    with koneksi() as conn:
        baris = conn.execute(
            "SELECT source_file, access_tier FROM document WHERE tenant_id = %s ORDER BY source_file",
            (tenant_id,),
        ).fetchall()
    return {b["source_file"]: b["access_tier"] for b in baris}


def tier_dokumen_untuk(daftar_sumber, tenant_id=DEFAULT_TENANT):
    """Peta source_file -> access_tier untuk sumber tertentu.

    Dipakai veto akhir: query seringkas mungkin, tepat sebelum jawaban
    disusun. Sumber yang tidak ada di tabel tidak muncul di peta, sehingga
    pemanggil bisa menolaknya (fail-closed).
    """
    sumber = list(dict.fromkeys(s for s in (daftar_sumber or []) if s))
    if not sumber:
        return {}
    with koneksi() as conn:
        baris = conn.execute(
            """
            SELECT source_file, access_tier FROM document
            WHERE tenant_id = %s AND source_file = ANY(%s)
            """,
            (tenant_id, sumber),
        ).fetchall()
    return {b["source_file"]: b["access_tier"] for b in baris}


def ubah_tier_dokumen(source_file, access_tier, tenant_id=DEFAULT_TENANT):
    """Ubah tier satu dokumen dan kembalikan tier lama + baru.

    Hanya metadata: tidak ada embedding yang disentuh. Sinkronisasi payload
    Qdrant dilakukan terpisah oleh `store.set_tier_dokumen()`.
    """
    with koneksi() as conn:
        lama = conn.execute(
            """
            SELECT access_tier FROM document
            WHERE tenant_id = %s AND source_file = %s FOR UPDATE
            """,
            (tenant_id, source_file),
        ).fetchone()
        if not lama:
            return None
        baru = conn.execute(
            """
            UPDATE document
            SET access_tier = %s, updated_at = now()
            WHERE tenant_id = %s AND source_file = %s
            RETURNING source_file, access_tier, updated_at
            """,
            (access_tier, tenant_id, source_file),
        ).fetchone()
    return {
        "source_file": baru["source_file"],
        "tier_lama": lama["access_tier"],
        "tier_baru": baru["access_tier"],
        "updated_at": baru["updated_at"],
    }


def catat_ubah_tier(
    source_file,
    tier_lama,
    tier_baru,
    *,
    oleh,
    role,
    titik_qdrant=0,
    tenant_id=DEFAULT_TENANT,
):
    """Riwayat perubahan tier. Dipisah dari audit_event (outcome-nya terbatas)."""
    with koneksi() as conn:
        conn.execute(
            """
            INSERT INTO document_tier_change
                (source_file, tier_lama, tier_baru, changed_by, role,
                 titik_qdrant, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                source_file,
                tier_lama,
                tier_baru,
                oleh,
                role,
                titik_qdrant,
                tenant_id,
            ),
        )


def daftar_dokumen(tier_diizinkan, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT source_file, title, access_tier, owner, classification,
                   valid_until, updated_at
            FROM document
            WHERE tenant_id = %s AND access_tier = ANY(%s)
            ORDER BY access_tier, source_file
            """,
            (tenant_id, list(tier_diizinkan)),
        ).fetchall()


def simpan_dokumen(
    source_file,
    title,
    access_tier,
    owner,
    classification,
    valid_until=None,
    tenant_id=DEFAULT_TENANT,
):
    with koneksi() as conn:
        conn.execute(
            """
            INSERT INTO document
                (source_file, title, access_tier, owner, classification,
                 valid_until, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (tenant_id, source_file) DO UPDATE SET
                title = EXCLUDED.title,
                access_tier = EXCLUDED.access_tier,
                owner = EXCLUDED.owner,
                classification = EXCLUDED.classification,
                valid_until = EXCLUDED.valid_until,
                updated_at = now()
            """,
            (
                source_file,
                title,
                access_tier,
                owner,
                classification,
                valid_until,
                tenant_id,
            ),
        )


# --- Pengguna --------------------------------------------------------------


def buat_user(email, password_hash, role, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            INSERT INTO app_user (email, password_hash, role, tenant_id)
            VALUES (%s, %s, %s, %s)
            RETURNING id, email, role, tenant_id, is_active, created_at
            """,
            (email.lower(), password_hash, role, tenant_id),
        ).fetchone()


def ambil_user(email):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, email, password_hash, role, tenant_id, is_active, created_at
            FROM app_user WHERE email = %s
            """,
            (email.lower(),),
        ).fetchone()


def daftar_user(tenant_id=None):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, email, role, tenant_id, is_active, created_at
            FROM app_user
            WHERE (%s::text IS NULL OR tenant_id = %s)
            ORDER BY tenant_id, id
            """,
            (tenant_id, tenant_id),
        ).fetchall()


def set_aktif(email, aktif):
    with koneksi() as conn:
        return conn.execute(
            "UPDATE app_user SET is_active = %s WHERE email = %s "
            "RETURNING id, email, role, tenant_id, is_active",
            (aktif, email.lower()),
        ).fetchone()


def ganti_password(email, password_hash):
    with koneksi() as conn:
        return conn.execute(
            "UPDATE app_user SET password_hash = %s WHERE email = %s "
            "RETURNING id, email, role, tenant_id",
            (password_hash, email.lower()),
        ).fetchone()


# --- Sesi ------------------------------------------------------------------


def buat_sesi(
    user_id, token_hash, expires_at, ip=None, user_agent=None, tenant_id=DEFAULT_TENANT
):
    with koneksi() as conn:
        return conn.execute(
            """
            INSERT INTO user_session
                (user_id, token_hash, expires_at, ip, user_agent, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, expires_at
            """,
            (user_id, token_hash, expires_at, ip, user_agent, tenant_id),
        ).fetchone()


def sesi_aktif(token_hash):
    """Sesi yang belum kedaluwarsa, belum dicabut, dan user-nya masih aktif."""
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT u.id, u.email, u.role, u.tenant_id, s.expires_at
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


def daftar_sesi_aktif(user_id, batas=50):
    """Sesi aktif milik satu user saja, terbaru dulu (manajemen perangkat)."""
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, created_at, expires_at, ip, user_agent, tenant_id,
                   token_hash
            FROM user_session
            WHERE user_id = %s AND revoked_at IS NULL AND expires_at > now()
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, int(batas)),
        ).fetchall()


def cabut_sesi_pengguna(user_id, session_id):
    """Cabut satu sesi bila milik user tersebut; milik orang lain = 0 baris."""
    with koneksi() as conn:
        return conn.execute(
            "UPDATE user_session SET revoked_at = now() "
            "WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
            (session_id, user_id),
        ).rowcount


def bersihkan_sesi_usang(umur_hari=30, *, apply=False):
    """Hitung (atau hapus, bila apply) sesi kedaluwarsa/dicabut yang basi.

    Dipakai maintenance terjadwal supaya user_session tidak tumbuh tanpa
    batas; token_hash sesi aktif tidak pernah tersentuh.
    """
    syarat = (
        "(expires_at IS NOT NULL AND expires_at < now() - make_interval(days => %s))"
        " OR (revoked_at IS NOT NULL AND revoked_at < now() - make_interval(days => %s))"
    )
    nilai = (int(umur_hari), int(umur_hari))
    with koneksi() as conn:
        baris = conn.execute(
            f"SELECT count(*) AS n FROM user_session WHERE {syarat}", nilai
        ).fetchone()
        kandidat = int(baris["n"]) if baris else 0
        terhapus = 0
        if apply and kandidat:
            terhapus = conn.execute(
                f"DELETE FROM user_session WHERE {syarat}", nilai
            ).rowcount
    return {
        "kandidat": kandidat,
        "terhapus": int(terhapus or 0),
        "diterapkan": bool(apply),
    }


# --- Pembatasan percobaan login -------------------------------------------
# Disimpan di database supaya bertahan setelah restart dan berlaku lintas
# worker. Jendela waktu dihitung ulang setiap kali dibaca, bukan disimpan.


def _hash_email_gagal(email):
    """Hash email ternormalisasi untuk dimensi per-akun; None bila kosong.

    Email mentah tidak disimpan di login_failure: alamat yang dicoba
    penyerang bukan milik penyerang, dan tabel ini tidak perlu menyimpan
    PII tambahan.
    """
    if not email or not str(email).strip():
        return None
    return hashlib.sha256(str(email).strip().lower().encode("utf-8")).hexdigest()


def catat_gagal_login(ip, email=None, *, simpan_detik=3600):
    """Catat satu kegagalan login, sekaligus buang riwayat yang sudah basi."""
    with koneksi() as conn:
        conn.execute(
            "DELETE FROM login_failure WHERE ts < now() - make_interval(secs => %s)",
            (simpan_detik,),
        )
        conn.execute(
            "INSERT INTO login_failure (ip, email_hash) VALUES (%s, %s)",
            (ip, _hash_email_gagal(email)),
        )


def jumlah_gagal_login(ip, jendela_detik=60, *, email=None):
    """Hitung kegagalan dalam jendela: per IP, dan per akun bila email diberi.

    `ip=None` berarti hitung murni per akun. Tanpa email, perilaku lama
    (murni per IP) dipertahankan persis.
    """
    email_hash = _hash_email_gagal(email)
    syarat = ["ts > now() - make_interval(secs => %s)"]
    nilai = [jendela_detik]
    if ip is not None:
        syarat.append("ip = %s")
        nilai.append(ip)
    if email_hash is not None:
        syarat.append("email_hash = %s")
        nilai.append(email_hash)
    with koneksi() as conn:
        baris = conn.execute(
            f"SELECT count(*) AS n FROM login_failure WHERE {' AND '.join(syarat)}",
            nilai,
        ).fetchone()
    return baris["n"]


def hapus_gagal_login(ip, email=None):
    """Login sukses: hapus riwayat pasangan (IP, akun) yang berhasil.

    Dengan email, hanya kegagalan akun itu dari IP itu yang dihapus —
    keberhasilan satu akun tidak lagi menyapu bersih kuota IP bersama
    (NAT) sehingga penyerang dari IP yang sama harus mulai dari nol lebih
    lambat. Tanpa email, perilaku lama (semua baris IP) untuk pemanggil
    lama/operator.
    """
    email_hash = _hash_email_gagal(email)
    with koneksi() as conn:
        if email_hash is None:
            return conn.execute(
                "DELETE FROM login_failure WHERE ip = %s", (ip,)
            ).rowcount
        return conn.execute(
            "DELETE FROM login_failure WHERE ip = %s AND email_hash = %s",
            (ip, email_hash),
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
    tenant_id=DEFAULT_TENANT,
):
    with koneksi() as conn:
        conn.execute(
            """
            INSERT INTO audit_event
                (user_email, role, question, outcome, reason, sources,
                 top_score, latency_ms, channel, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                tenant_id,
            ),
        )


def audit_terakhir(batas=20, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT ts, user_email, role, question, outcome, reason,
                   sources, top_score, latency_ms
            FROM audit_event
            WHERE tenant_id = %s
            ORDER BY id DESC LIMIT %s
            """,
            (tenant_id, batas),
        ).fetchall()


def hapus_audit_lama(sebelum: datetime):
    with koneksi() as conn:
        return conn.execute(
            "DELETE FROM audit_event WHERE ts < %s", (sebelum,)
        ).rowcount


# --- Kepatuhan -------------------------------------------------------------


def simpan_compliance_check(
    user_email,
    role,
    laporan,
    engine,
    temuan,
    latency_ms=None,
    channel="api",
    tenant_id=DEFAULT_TENANT,
):
    """Simpan satu pemeriksaan + temuannya. Kembalikan id dan temuan ber-id."""
    with koneksi() as conn:
        cek = conn.execute(
            """
            INSERT INTO compliance_check
                (user_email, role, laporan, engine, jumlah_temuan,
                 latency_ms, channel, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, ts
            """,
            (
                user_email,
                role,
                (laporan or "")[:20000],
                engine,
                len(temuan),
                latency_ms,
                channel,
                tenant_id,
            ),
        ).fetchone()
        hasil = []
        for t in temuan:
            baris = conn.execute(
                """
                INSERT INTO compliance_finding
                    (check_id, rule_id, status, severity, source_file,
                     section_title, evidence, reason, tenant_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    cek["id"],
                    t["rule_id"],
                    t["status"],
                    t["severity"],
                    t.get("source_file"),
                    t.get("section_title"),
                    t.get("evidence"),
                    t.get("reason"),
                    tenant_id,
                ),
            ).fetchone()
            hasil.append({**t, "id": baris["id"]})
        return {"id": cek["id"], "ts": cek["ts"], "temuan": hasil}


def daftar_compliance_checks(batas=20, user_email=None, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, ts, user_email, role, engine, jumlah_temuan, latency_ms
            FROM compliance_check
            WHERE tenant_id = %s
              AND (%s::text IS NULL OR user_email = %s)
            ORDER BY id DESC LIMIT %s
            """,
            (tenant_id, user_email, user_email, batas),
        ).fetchall()


def ambil_compliance_check(check_id, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            "SELECT * FROM compliance_check WHERE id = %s AND tenant_id = %s",
            (check_id, tenant_id),
        ).fetchone()


def ambil_findings(check_id, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT id, check_id, rule_id, status, severity, source_file,
                   section_title, evidence, reason, created_at
            FROM compliance_finding
            WHERE check_id = %s AND tenant_id = %s
            ORDER BY id
            """,
            (check_id, tenant_id),
        ).fetchall()


def ambil_finding(finding_id, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            "SELECT * FROM compliance_finding WHERE id = %s AND tenant_id = %s",
            (finding_id, tenant_id),
        ).fetchone()


# --- Deviasi & tindak lanjut ----------------------------------------------


def buat_deviasi(
    finding_id, owner_email, due_date=None, created_by=None, tenant_id=DEFAULT_TENANT
):
    with koneksi() as conn:
        return conn.execute(
            """
            INSERT INTO deviation
                (finding_id, owner_email, due_date, created_by, tenant_id)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (finding_id, owner_email.lower(), due_date, created_by, tenant_id),
        ).fetchone()


def ambil_deviasi(deviasi_id, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT d.*, f.rule_id, f.severity, f.source_file, f.section_title
            FROM deviation d
            JOIN compliance_finding f ON f.id = d.finding_id
            WHERE d.id = %s AND d.tenant_id = %s
            """,
            (deviasi_id, tenant_id),
        ).fetchone()


def daftar_deviasi(status=None, owner_email=None, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT d.*, f.rule_id, f.severity, f.source_file, f.section_title
            FROM deviation d
            JOIN compliance_finding f ON f.id = d.finding_id
            WHERE d.tenant_id = %s
              AND (%s::text IS NULL OR d.status = %s)
              AND (%s::text IS NULL OR d.owner_email = %s)
            ORDER BY d.id DESC LIMIT 100
            """,
            (tenant_id, status, status, owner_email, owner_email),
        ).fetchall()


def tindak_lanjut_deviasi(
    deviasi_id, catatan, status_baru, author_email, tenant_id=DEFAULT_TENANT
):
    """Ubah status deviasi + catat follow-up dalam satu transaksi."""
    with koneksi() as conn:
        dev = conn.execute(
            "SELECT * FROM deviation WHERE id = %s AND tenant_id = %s FOR UPDATE",
            (deviasi_id, tenant_id),
        ).fetchone()
        if not dev:
            return None
        boleh, alasan = approval.transisi_deviasi(dev["status"], status_baru)
        if not boleh:
            raise ValueError(alasan)
        status_lama = dev["status"]
        baris = conn.execute(
            """
            UPDATE deviation
            SET status = %s,
                resolved_at = CASE
                    WHEN %s = 'resolved' THEN now()
                    ELSE resolved_at
                END,
                resolution_note = CASE
                    WHEN %s = 'resolved' THEN %s
                    ELSE resolution_note
                END
            WHERE id = %s AND tenant_id = %s
            RETURNING *
            """,
            (status_baru, status_baru, status_baru, catatan, deviasi_id, tenant_id),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO deviation_follow_up
                (deviation_id, author_email, note, status_from, status_to, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                deviasi_id,
                author_email,
                catatan,
                status_lama,
                status_baru,
                tenant_id,
            ),
        )
        return baris


# --- Aksi dengan persetujuan manusia --------------------------------------


def buat_action_request(
    requested_by, action_type, payload, reason, tenant_id=DEFAULT_TENANT
):
    with koneksi() as conn:
        return conn.execute(
            """
            INSERT INTO action_request
                (requested_by, action_type, payload, reason, tenant_id)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (requested_by, action_type, Jsonb(payload or {}), reason, tenant_id),
        ).fetchone()


def daftar_action_requests(status=None, requested_by=None, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            """
            SELECT *
            FROM action_request
            WHERE tenant_id = %s
              AND (%s::text IS NULL OR status = %s)
              AND (%s::text IS NULL OR requested_by = %s)
            ORDER BY id DESC LIMIT 100
            """,
            (tenant_id, status, status, requested_by, requested_by),
        ).fetchall()


def ambil_action_request(action_id, tenant_id=DEFAULT_TENANT):
    with koneksi() as conn:
        return conn.execute(
            "SELECT * FROM action_request WHERE id = %s AND tenant_id = %s",
            (action_id, tenant_id),
        ).fetchone()


def notifikasi(email, role, tenant_id=DEFAULT_TENANT):
    """Inbox polling dari tabel yang sudah ada. Tanpa tabel baru."""
    with koneksi() as conn:
        deviasi = conn.execute(
            """
            SELECT d.id, d.status, d.due_date, d.created_at,
                   f.rule_id, f.severity, f.source_file
            FROM deviation d
            JOIN compliance_finding f ON f.id = d.finding_id
            WHERE d.tenant_id = %s
              AND d.owner_email = %s AND d.status <> 'resolved'
            ORDER BY d.due_date NULLS LAST, d.id DESC
            LIMIT 50
            """,
            (tenant_id, email),
        ).fetchall()
        menunggu = conn.execute(
            """
            SELECT id, action_type, reason, ts
            FROM action_request
            WHERE tenant_id = %s AND requested_by = %s AND status = 'pending'
            ORDER BY id DESC LIMIT 50
            """,
            (tenant_id, email),
        ).fetchall()
        perlu = []
        if role in ("admin", "approver"):
            perlu = conn.execute(
                """
                SELECT id, action_type, reason, requested_by, ts
                FROM action_request
                WHERE tenant_id = %s AND status = 'pending' AND requested_by <> %s
                ORDER BY id DESC LIMIT 50
                """,
                (tenant_id, email),
            ).fetchall()
    return {
        "deviasi": deviasi,
        "menunggu": menunggu,
        "perlu_persetujuan": perlu,
    }


def putuskan_action_request(action_id, decision, aktor, note, tenant_id=DEFAULT_TENANT):
    """Setujui/tolak aksi. Aksi deterministik dieksekusi di transaksi sama."""
    if decision not in ("approved", "rejected"):
        raise ValueError("keputusan harus 'approved' atau 'rejected'")
    with koneksi() as conn:
        aksi = conn.execute(
            """
            SELECT * FROM action_request
            WHERE id = %s AND tenant_id = %s FOR UPDATE
            """,
            (action_id, tenant_id),
        ).fetchone()
        if not aksi:
            return None
        boleh, alasan = approval.boleh_memutuskan(aksi, aktor)
        if not boleh:
            raise ValueError(alasan)

        conn.execute(
            """
            UPDATE action_request
            SET status = %s,
                decided_by = %s,
                decided_at = now(),
                decision_note = %s
            WHERE id = %s AND tenant_id = %s
            """,
            (decision, (aktor or {}).get("email"), note, action_id, tenant_id),
        )
        conn.execute(
            """
            INSERT INTO approval_event
                (action_id, actor_email, actor_role, decision, note, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                action_id,
                (aktor or {}).get("email"),
                (aktor or {}).get("role"),
                decision,
                note,
                tenant_id,
            ),
        )
        eksekusi = None
        if decision == "approved" and approval.aksi_deterministik(aksi["action_type"]):
            eksekusi = _eksekusi_aksi(conn, aksi, aktor, note)
        hasil = conn.execute(
            "SELECT * FROM action_request WHERE id = %s AND tenant_id = %s",
            (action_id, tenant_id),
        ).fetchone()
        return {**hasil, "eksekusi": eksekusi}


def tandai_aksi_tereksekusi(action_id, note):
    """Tandai aksi selesai. None kalau sudah pernah dieksekusi (idempoten)."""
    with koneksi() as conn:
        return conn.execute(
            """
            UPDATE action_request
            SET executed_at = now(), execution_note = %s
            WHERE id = %s AND executed_at IS NULL
            RETURNING *
            """,
            (note, action_id),
        ).fetchone()


def catat_eksekusi_gagal(action_id, note):
    """Simpan alasan gagal tanpa mengubah status approval atau executed_at."""
    with koneksi() as conn:
        return conn.execute(
            """
            UPDATE action_request
            SET execution_note = %s
            WHERE id = %s AND executed_at IS NULL
            RETURNING *
            """,
            (note, action_id),
        ).fetchone()


def simpan_penawaran(
    action_id,
    nomor,
    pelanggan_nama,
    pelanggan_kontak,
    items,
    subtotal,
    diskon,
    total,
    file_path,
    sha256,
    created_by=None,
):
    with koneksi() as conn:
        baris = conn.execute(
            """
            INSERT INTO quotation
                (action_id, nomor, pelanggan_nama, pelanggan_kontak, items,
                 subtotal, diskon, total, file_path, sha256, created_by,
                 tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    (SELECT tenant_id FROM action_request WHERE id = %s))
            ON CONFLICT (action_id) DO NOTHING
            RETURNING *
            """,
            (
                action_id,
                nomor,
                pelanggan_nama,
                pelanggan_kontak,
                Jsonb(items),
                subtotal,
                diskon,
                total,
                file_path,
                sha256,
                created_by,
                action_id,
            ),
        ).fetchone()
        if not baris:
            baris = conn.execute(
                "SELECT * FROM quotation WHERE action_id = %s", (action_id,)
            ).fetchone()
    return baris


def ambil_penawaran(action_id):
    with koneksi() as conn:
        return conn.execute(
            "SELECT * FROM quotation WHERE action_id = %s", (action_id,)
        ).fetchone()


def simpan_jadwal(
    action_id,
    pelanggan_nama,
    pelanggan_kontak,
    mulai,
    selesai,
    lokasi,
    catatan,
    ics_path,
    sha256,
    created_by=None,
):
    with koneksi() as conn:
        baris = conn.execute(
            """
            INSERT INTO appointment
                (action_id, pelanggan_nama, pelanggan_kontak, mulai, selesai,
                 lokasi, catatan, ics_path, sha256, created_by, tenant_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    (SELECT tenant_id FROM action_request WHERE id = %s))
            ON CONFLICT (action_id) DO NOTHING
            RETURNING *
            """,
            (
                action_id,
                pelanggan_nama,
                pelanggan_kontak,
                mulai,
                selesai,
                lokasi,
                catatan,
                ics_path,
                sha256,
                created_by,
                action_id,
            ),
        ).fetchone()
        if not baris:
            baris = conn.execute(
                "SELECT * FROM appointment WHERE action_id = %s", (action_id,)
            ).fetchone()
    return baris


def ambil_jadwal(action_id):
    with koneksi() as conn:
        return conn.execute(
            "SELECT * FROM appointment WHERE action_id = %s", (action_id,)
        ).fetchone()


def slot_terpakai(mulai, tenant_id=DEFAULT_TENANT):
    """True kalau sudah ada kunjungan tenant ini yang mulai pada waktu sama.

    Unique constraint di tabel tetap menjadi penjaga terakhir; fungsi ini
    hanya memberi pesan yang ramah sebelum INSERT dicoba.
    """
    with koneksi() as conn:
        return (
            conn.execute(
                "SELECT 1 FROM appointment WHERE mulai = %s AND tenant_id = %s",
                (mulai, tenant_id),
            ).fetchone()
            is not None
        )


def ambil_atau_buat_outbound(action_id, event, url, idempotency_key, signature):
    """Satu baris pengiriman per aksi. Retry memakai idempotency key yang sama."""
    with koneksi() as conn:
        baris = conn.execute(
            "SELECT * FROM outbound_delivery WHERE action_id = %s", (action_id,)
        ).fetchone()
        if baris:
            return baris
        return conn.execute(
            """
            INSERT INTO outbound_delivery
                (action_id, event, url, idempotency_key, signature, tenant_id)
            VALUES (%s, %s, %s, %s, %s,
                    (SELECT tenant_id FROM action_request WHERE id = %s))
            RETURNING *
            """,
            (action_id, event, url, idempotency_key, signature, action_id),
        ).fetchone()


def selesai_outbound(
    action_id,
    status,
    *,
    response_status=None,
    response_body=None,
    error=None,
    signature=None,
):
    with koneksi() as conn:
        return conn.execute(
            """
            UPDATE outbound_delivery
            SET status = %s,
                attempts = attempts + 1,
                response_status = COALESCE(%s, response_status),
                response_body = COALESCE(%s, response_body),
                error = %s,
                signature = COALESCE(%s, signature),
                sent_at = CASE WHEN %s = 'sent' THEN now() ELSE sent_at END
            WHERE action_id = %s
            RETURNING *
            """,
            (
                status,
                response_status,
                response_body,
                error,
                signature,
                status,
                action_id,
            ),
        ).fetchone()


def ambil_outbound(action_id):
    with koneksi() as conn:
        return conn.execute(
            "SELECT * FROM outbound_delivery WHERE action_id = %s", (action_id,)
        ).fetchone()


def _eksekusi_aksi(conn, aksi, aktor, note):
    """Eksekusi aksi deterministik yang sudah disetujui. Raise = rollback."""
    if aksi["action_type"] != "tutup_deviasi":
        return None
    payload = aksi.get("payload") or {}
    deviasi_id = payload.get("deviation_id")
    if not isinstance(deviasi_id, int):
        raise ValueError("payload.deviation_id wajib berupa integer")
    tenant_id = aksi.get("tenant_id") or DEFAULT_TENANT

    dev = conn.execute(
        """
        SELECT * FROM deviation
        WHERE id = %s AND tenant_id = %s FOR UPDATE
        """,
        (deviasi_id, tenant_id),
    ).fetchone()
    if not dev:
        raise ValueError(f"deviasi {deviasi_id} tidak ditemukan")

    if dev["status"] == "resolved":
        # Idempoten: jangan tulis ulang resolved_at / resolution_note.
        conn.execute(
            """
            UPDATE action_request
            SET executed_at = now(), execution_note = %s
            WHERE id = %s
            """,
            (f"deviasi {deviasi_id} sudah resolved; tidak ada perubahan", aksi["id"]),
        )
        return {
            "action_type": aksi["action_type"],
            "deviation_id": deviasi_id,
            "status": "already_resolved",
        }

    conn.execute(
        """
        UPDATE deviation
        SET status = 'resolved',
            resolved_at = now(),
            resolution_note = %s
        WHERE id = %s AND tenant_id = %s
        """,
        (
            f"Ditutup lewat persetujuan aksi #{aksi['id']}: {note}",
            deviasi_id,
            tenant_id,
        ),
    )
    conn.execute(
        """
        INSERT INTO deviation_follow_up
            (deviation_id, author_email, note, status_from, status_to, tenant_id)
        VALUES (%s, %s, %s, %s, 'resolved', %s)
        """,
        (
            deviasi_id,
            f"system:approval:{(aktor or {}).get('email')}",
            f"Aksi #{aksi['id']} disetujui: {note}",
            dev["status"],
            tenant_id,
        ),
    )
    conn.execute(
        """
        UPDATE action_request
        SET executed_at = now(), execution_note = %s
        WHERE id = %s
        """,
        (f"deviasi {deviasi_id} ditutup", aksi["id"]),
    )
    return {
        "action_type": aksi["action_type"],
        "deviation_id": deviasi_id,
        "status": "executed",
    }
