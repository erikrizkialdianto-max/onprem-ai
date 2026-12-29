"""
Migrasi skema + seed metadata dokumen.

Jalankan:  python -m onprem_ai db migrate
"""

import hashlib
from pathlib import Path

from onprem_ai import __version__
from onprem_ai.db.connection import koneksi
from onprem_ai.db.repository import simpan_dokumen
from onprem_ai.rag import acl

SCHEMA = Path(__file__).with_name("schema.sql")

# Metadata awal. owner/classification sengaja eksplisit: di sistem nyata ini
# yang menentukan siapa boleh melihat, bukan nama file.
SEED = {
    "produk.md": ("Katalog Produk", "public", "tim-produk", "internal"),
    "faq_operasional.md": ("FAQ Operasional", "public", "tim-operasi", "internal"),
    "sop_kunjungan.md": ("SOP Kunjungan Toko", "public", "tim-sales", "internal"),
    "kebijakan_retur.md": (
        "Kebijakan Retur dan Garansi",
        "public",
        "tim-operasi",
        "internal",
    ),
    "harga_distributor.md": (
        "Daftar Harga Distributor",
        "restricted",
        "tim-sales",
        "rahasia",
    ),
    "kebijakan_keamanan.md": (
        "Kebijakan Keamanan AI",
        "restricted",
        "tim-keamanan",
        "rahasia",
    ),
}


def migrasi():
    sql = SCHEMA.read_text(encoding="utf-8")
    checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
    with koneksi() as conn:
        conn.execute(sql)
        conn.execute(
            """
            INSERT INTO schema_migration (version, checksum)
            VALUES (%s, %s)
            ON CONFLICT (version) DO UPDATE SET
                checksum = EXCLUDED.checksum,
                applied_at = now()
            """,
            (__version__, checksum),
        )

    for sumber, (judul, tier, owner, klasifikasi) in SEED.items():
        simpan_dokumen(sumber, judul, tier, owner, klasifikasi)

    # Akun demo untuk halaman /demo (auto-login hanya dari localhost,
    # kredensial tertulis di demo.html). Idempoten: yang sudah ada
    # dilewati — tanpa ini demo selalu gagal login 401 di instalasi baru.
    from onprem_ai.auth import service as auth

    for email, password, role in (
        ("publik@onprem.local", "PublikAman2026!", "public"),
        ("admin@onprem.local", "AdminRahasia2026!", "admin"),
    ):
        try:
            auth.buat_user(email, password, role)
        except auth.AuthError:
            pass

    # Pastikan tabel document dan kebijakan statis tidak saling bertentangan.
    berbeda = {
        s: (acl.tier_dokumen(s), t)
        for s, (_, t, _, _) in SEED.items()
        if acl.tier_dokumen(s) != t
    }
    return berbeda


def main():
    berbeda = migrasi()
    print("=== MIGRASI SELESAI ===")
    print(
        "Tabel : schema_migration, document, document_tier_change, app_user, user_session, audit_event, "
        "compliance_check, compliance_finding, deviation, "
        "deviation_follow_up, action_request, approval_event, "
        "quotation, appointment, outbound_delivery, login_failure, rate_limit_bucket"
    )
    print(f"Seed  : {len(SEED)} dokumen")
    if berbeda:
        print(f"PERINGATAN: tier statis berbeda dari seed: {berbeda}")
        print("Perbarui STATIC_POLICY di acl.py supaya konsisten.")
    return 1 if berbeda else 0
