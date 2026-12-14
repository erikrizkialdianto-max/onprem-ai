"""Uji kebijakan persetujuan manusia dan transisi deviasi. Tanpa database."""

from onprem_ai.compliance import approval

ADMIN = {"email": "admin@local", "role": "admin"}
APPROVER = {"email": "approver@local", "role": "approver"}
STAF = {"email": "staf@local", "role": "restricted"}
PEMOHON = {"email": "pemohon@local", "role": "restricted"}


def test_transisi_deviasi_sah():
    assert approval.transisi_deviasi("open", "acknowledged") == (True, None)
    assert approval.transisi_deviasi("open", "resolved") == (True, None)
    assert approval.transisi_deviasi("acknowledged", "resolved") == (True, None)


def test_transisi_deviasi_tidak_sah():
    boleh, alasan = approval.transisi_deviasi("resolved", "open")
    assert not boleh
    assert "tidak diizinkan" in alasan
    assert approval.transisi_deviasi("open", "open")[0] is False
    assert approval.transisi_deviasi("open", "hilang")[0] is False


def test_admin_lain_boleh_memutuskan():
    aksi = {"status": "pending", "requested_by": "pemohon@local"}
    assert approval.boleh_memutuskan(aksi, ADMIN) == (True, None)


def test_pemohon_tidak_boleh_menyetujui_sendiri():
    aksi = {"status": "pending", "requested_by": "admin@local"}
    boleh, alasan = approval.boleh_memutuskan(aksi, ADMIN)
    assert not boleh
    assert "sendiri" in alasan


def test_approver_lain_boleh_memutuskan_tanpa_hak_admin_lain():
    aksi = {"status": "pending", "requested_by": "pemohon@local"}
    assert approval.boleh_memutuskan(aksi, APPROVER) == (True, None)
    assert approval.boleh_menyetujui_role("approver")
    assert not approval.boleh_menyetujui_role("restricted")


def test_approver_pemohon_tidak_boleh_menyetujui_sendiri():
    aksi = {"status": "pending", "requested_by": "approver@local"}
    boleh, alasan = approval.boleh_memutuskan(aksi, APPROVER)
    assert not boleh
    assert "sendiri" in alasan


def test_non_admin_tidak_boleh_memutuskan():
    aksi = {"status": "pending", "requested_by": "pemohon@local"}
    boleh, alasan = approval.boleh_memutuskan(aksi, STAF)
    assert not boleh
    assert "admin" in alasan
    assert "approver" in alasan


def test_aksi_yang_sudah_diputuskan_tidak_bisa_diputuskan_lagi():
    aksi = {"status": "approved", "requested_by": "pemohon@local"}
    boleh, alasan = approval.boleh_memutuskan(aksi, ADMIN)
    assert not boleh
    assert "pending" in alasan


def test_pemilik_dan_admin_boleh_menindaklanjuti():
    dev = {"owner_email": "staf@local"}
    assert approval.boleh_menindaklanjuti(dev, STAF) == (True, None)
    assert approval.boleh_menindaklanjuti(dev, ADMIN) == (True, None)


def test_orang_lain_tidak_boleh_menindaklanjuti():
    dev = {"owner_email": "staf@local"}
    boleh, alasan = approval.boleh_menindaklanjuti(dev, PEMOHON)
    assert not boleh
    assert "pemilik" in alasan


def test_penutupan_langsung_hanya_admin_atau_approver():
    assert approval.boleh_menutup_langsung(ADMIN) == (True, None)
    assert approval.boleh_menutup_langsung(APPROVER) == (True, None)
    boleh, alasan = approval.boleh_menutup_langsung(STAF)
    assert not boleh
    assert "tutup_deviasi" in alasan


def test_hanya_aksi_deterministik_yang_dieksekusi_otomatis():
    assert approval.aksi_deterministik("tutup_deviasi")
    assert not approval.aksi_deterministik("kirim_email")
