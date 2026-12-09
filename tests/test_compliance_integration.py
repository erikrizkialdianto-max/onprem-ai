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

        inbox = repository.notifikasi(staf, "restricted")
        assert any(d["id"] == dev_id for d in inbox["deviasi"])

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

        inbox_admin = repository.notifikasi(admin2, "admin")
        assert any(a["id"] == aksi["id"] for a in inbox_admin["perlu_persetujuan"])
        assert not repository.notifikasi(admin2, "admin")["menunggu"]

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
        assert not repository.notifikasi(admin1, "admin")["menunggu"]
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


def test_aksi_tutup_deviasi_idempoten():
    """Deviasi yang sudah resolved tidak ditulis ulang oleh approval."""
    staf = _buat_user("restricted")
    admin1 = _buat_user("admin")
    admin2 = _buat_user("admin")
    check_id = None
    try:
        cek = repository.simpan_compliance_check(
            user_email=staf,
            role="restricted",
            laporan="Laporan uji idempoten.",
            engine="rule",
            temuan=[
                {
                    "rule_id": "T-02",
                    "status": "violation",
                    "severity": "medium",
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

        repository.tindak_lanjut_deviasi(
            dev_id, "Sudah diselesaikan manual.", "resolved", admin1
        )
        catatan = repository.ambil_deviasi(dev_id)["resolution_note"]

        aksi = repository.buat_action_request(
            admin1,
            "tutup_deviasi",
            {"deviation_id": dev_id},
            "Mencoba menutup deviasi yang sudah selesai.",
        )
        hasil = repository.putuskan_action_request(
            aksi["id"],
            "approved",
            {"email": admin2, "role": "admin"},
            "Setuju.",
        )
        assert hasil["eksekusi"]["status"] == "already_resolved"
        sesudah = repository.ambil_deviasi(dev_id)
        assert sesudah["status"] == "resolved"
        assert sesudah["resolution_note"] == catatan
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
