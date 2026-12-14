"""
Kebijakan persetujuan manusia dan transisi status deviasi.

Semua keputusan yang mengubah keadaan harus melewati fungsi di modul ini,
bukan dicek ad-hoc di route. Tujuannya supaya aturan pemisahan tugas
(separation of duties) hanya punya satu sumber kebenaran dan mudah diuji.
"""

from __future__ import annotations

STATUS_DEVIASI = ("open", "acknowledged", "resolved")

# Transisi yang diizinkan. Deviasi yang sudah resolved tidak dibuka lagi;
# kalau masalah muncul kembali, buat deviasi baru agar riwayatnya utuh.
TRANSISI_DEVIASI = {
    "open": {"acknowledged", "resolved"},
    "acknowledged": {"resolved"},
    "resolved": set(),
}

# Aksi yang dieksekusi DI DALAM transaksi approval. Aksi outbound (PDF,
# jadwal, webhook) sengaja tidak ada di sini karena menyentuh file/jaringan;
# executor-nya berjalan setelah approval commit (lihat outbound/executor.py).
AKSI_DETERMINISTIK = {"tutup_deviasi"}

# Approver adalah penanggung jawab persetujuan, terpisah dari admin sistem.
# Approver tidak otomatis mendapat hak admin lain (ubah tier, audit global,
# kelola user).
ROLE_PERSETUJUAN = ("admin", "approver")


def boleh_menyetujui_role(role) -> bool:
    return role in ROLE_PERSETUJUAN


def transisi_deviasi(status_lama: str, status_baru: str):
    """Kembalikan (boleh, alasan). Alasan None bila transisi sah."""
    if status_lama not in STATUS_DEVIASI:
        return False, f"status deviasi tidak dikenal: {status_lama!r}"
    if status_baru not in STATUS_DEVIASI:
        return False, f"status tujuan tidak dikenal: {status_baru!r}"
    if status_baru == status_lama:
        return False, "status tidak berubah"
    if status_baru not in TRANSISI_DEVIASI[status_lama]:
        return False, f"transisi {status_lama} -> {status_baru} tidak diizinkan"
    return True, None


def boleh_menindaklanjuti(deviasi: dict, aktor: dict):
    """Pemilik deviasi atau admin. Kembalikan (boleh, alasan)."""
    email = ((aktor or {}).get("email") or "").strip().lower()
    role = (aktor or {}).get("role")
    if boleh_menyetujui_role(role):
        return True, None
    pemilik = (deviasi.get("owner_email") or "").strip().lower()
    if email and email == pemilik:
        return True, None
    return False, "hanya pemilik deviasi atau admin yang boleh menindaklanjuti"


def boleh_menutup_langsung(aktor: dict):
    """Penutupan deviasi tanpa alur aksi hanya untuk admin/approver."""
    if boleh_menyetujui_role((aktor or {}).get("role")):
        return True, None
    return False, (
        "penutupan deviasi butuh role admin/approver; ajukan aksi 'tutup_deviasi'"
    )


def boleh_memutuskan(aksi: dict, aktor: dict):
    """Gerbang persetujuan: admin/approver, bukan pemohon, masih pending."""
    if (aksi or {}).get("status") != "pending":
        return False, f"aksi berstatus {aksi.get('status')!r}, bukan pending"
    email = ((aktor or {}).get("email") or "").strip().lower()
    role = (aktor or {}).get("role")
    if not boleh_menyetujui_role(role):
        return False, "butuh role admin/approver untuk menyetujui atau menolak aksi"
    pemohon = (aksi.get("requested_by") or "").strip().lower()
    if email and email == pemohon:
        return False, "pemohon tidak boleh menyetujui aksinya sendiri"
    return True, None


def aksi_deterministik(action_type: str) -> bool:
    return action_type in AKSI_DETERMINISTIK
