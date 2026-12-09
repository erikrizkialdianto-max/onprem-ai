"""
Uji integrasi alur kepatuhan -> deviasi -> persetujuan manusia.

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


def _buat_user(role):
    email = f"uji-{role}-{uuid.uuid4().hex[:8]}@onprem.local"
    service.buat_user(email, "kalimat-panjang-sekali", role)
    return email


def test_alur_deviasi_sampai_disetujui_admin_lain():
    staf = _buat_user("restricted")
    admin1 = _buat_user("admin")
    admin2 = _buat_user("admin")
    check_id = None
    try:
        cek = repository.simpan_compliance_check(
            user_email=staf,
            role="restricted",
            laporan="Laporan uji integrasi.",
            engine="rule",
            temuan=[
                {
                    "rule_id": "T-01",
                    "status": "violation",
                    "severity": "high",
                    "source_file": "sop_kunjungan.md",
                    "section_title": "Uji",
                    "evidence": None,
                    "reason": "uji integrasi",
                }
            ],
        )
        check_id = cek["id"]
        finding_id = cek["temuan"][0]["id"]

        dev = repository.buat_deviasi(finding_id, staf, None, staf)
        dev_id = dev["id"]
        assert dev["status"] == "open"

        dev = repository.tindak_lanjut_deviasi(
            dev_id, "Sudah dicek atasan.", "acknowledged", staf
        )
        assert dev["status"] == "acknowledged"

        aksi = repository.buat_action_request(
            admin1,
            "tutup_deviasi",
            {"deviation_id": dev_id},
            "Bukti perbaikan sudah lengkap.",
        )

        with pytest.raises(ValueError, match="sendiri"):
            repository.putuskan_action_request(
                aksi["id"],
                "approved",
                {"email": admin1, "role": "admin"},
                "mencoba menyetujui sendiri",
            )

        hasil = repository.putuskan_action_request(
            aksi["id"],
            "approved",
            {"email": admin2, "role": "admin"},
            "Bukti sesuai.",
        )
        assert hasil["status"] == "approved"
        assert hasil["eksekusi"]["status"] == "executed"
        assert repository.ambil_deviasi(dev_id)["status"] == "resolved"
    finally:
        with connection.koneksi() as conn:
            if check_id is not None:
                conn.execute("DELETE FROM compliance_check WHERE id = %s", (check_id,))
            conn.execute(
                "DELETE FROM action_request WHERE requested_by = %s", (admin1,)
            )
            conn.execute(
                "DELETE FROM app_user WHERE email = ANY(%s)",
                ([staf, admin1, admin2],),
            )
