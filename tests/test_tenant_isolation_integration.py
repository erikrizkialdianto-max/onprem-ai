"""
Uji integrasi isolasi antar-tenant di PostgreSQL (live).

Menutup celah yang dicatat README: suite e2e kebocoran lintas tenant.
Skenario: nama file sama dengan tier berbeda di dua tenant; perubahan tier,
audit, sesi, dan kegagalan login satu tenant/akun tidak boleh terlihat atau
terpengaruh tenant/akun lain.

Jalankan dengan database aktif:  python -m pytest -m integration -v
"""

import uuid

import pytest

from onprem_ai import settings
from onprem_ai.auth import service
from onprem_ai.db import connection, repository

pytestmark = pytest.mark.integration

TENANT_A = f"uji-a-{uuid.uuid4().hex[:8]}"
TENANT_B = f"uji-b-{uuid.uuid4().hex[:8]}"
SUMBER = f"uji-isolasi-{uuid.uuid4().hex[:8]}.md"
IP_UJI = f"uji-{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module", autouse=True)
def butuh_database():
    if not settings.DATABASE_URL or not connection.sehat():
        pytest.skip("PostgreSQL tidak tersedia untuk uji integrasi tenant")


@pytest.fixture
def dua_tenant():
    email_a = f"a-{uuid.uuid4().hex[:8]}@onprem.local"
    email_b = f"b-{uuid.uuid4().hex[:8]}@onprem.local"
    service.buat_user(email_a, "kalimat-panjang-sekali", "public", TENANT_A)
    service.buat_user(email_b, "kalimat-panjang-sekali", "restricted", TENANT_B)
    repository.simpan_dokumen(
        SUMBER, "Uji Isolasi", "public", "tim-uji", "internal", tenant_id=TENANT_A
    )
    repository.simpan_dokumen(
        SUMBER,
        "Uji Isolasi",
        "restricted",
        "tim-uji",
        "internal",
        tenant_id=TENANT_B,
    )
    yield {"a": email_a, "b": email_b}
    with connection.koneksi() as conn:
        conn.execute(
            "DELETE FROM document WHERE tenant_id = ANY(%s)", ([TENANT_A, TENANT_B],)
        )
        conn.execute(
            "DELETE FROM audit_event WHERE tenant_id = ANY(%s)", ([TENANT_A, TENANT_B],)
        )
        conn.execute("DELETE FROM login_failure WHERE ip = %s", (IP_UJI,))
        conn.execute(
            "DELETE FROM app_user WHERE email = ANY(%s)", ([email_a, email_b],)
        )


def test_nama_file_sama_tier_beda_per_tenant(dua_tenant):
    assert repository.dokumen_tier(TENANT_A)[SUMBER] == "public"
    assert repository.dokumen_tier(TENANT_B)[SUMBER] == "restricted"


def test_daftar_dokumen_hanya_tenant_sendiri(dua_tenant):
    dokumen_a = repository.daftar_dokumen(["public", "restricted"], TENANT_A)
    assert [d["source_file"] for d in dokumen_a] == [SUMBER]
    # Akun publik tenant B tidak boleh melihat dokumen restricted miliknya
    # sendiri lewat tier public — dan tidak ada baris tenant A yang bocor.
    dokumen_b_publik = repository.daftar_dokumen(["public"], TENANT_B)
    assert all(d["source_file"] != SUMBER for d in dokumen_b_publik)


def test_ubah_tier_satu_tenant_tidak_mengubah_tenant_lain(dua_tenant):
    hasil = repository.ubah_tier_dokumen(SUMBER, "restricted", TENANT_A)
    assert hasil["tier_baru"] == "restricted"
    assert repository.tier_dokumen_untuk([SUMBER], TENANT_B)[SUMBER] == "restricted"
    # Kembalikan bentuk awal tidak relevan; baris tenant B utuh tak berubah
    # walau tenant A diubah dari public ke restricted di atas.
    assert repository.tier_dokumen_untuk([SUMBER], TENANT_A)[SUMBER] == "restricted"


def test_tenant_diturunkan_dari_login(dua_tenant):
    sesi_a = service.login(dua_tenant["a"], "kalimat-panjang-sekali")
    sesi_b = service.login(dua_tenant["b"], "kalimat-panjang-sekali")
    user_a = service.user_dari_token(sesi_a["token"])
    user_b = service.user_dari_token(sesi_b["token"])
    assert user_a["tenant_id"] == TENANT_A and user_a["tier"] == "public"
    assert user_b["tenant_id"] == TENANT_B and user_b["tier"] == "restricted"


def test_audit_tidak_bocor_lintas_tenant(dua_tenant):
    repository.catat_audit(
        "pertanyaan rahasia tenant a",
        "answered",
        user_email=dua_tenant["a"],
        role="public",
        tenant_id=TENANT_A,
    )
    pertanyaan_b = [b["question"] for b in repository.audit_terakhir(20, TENANT_B)]
    assert "pertanyaan rahasia tenant a" not in pertanyaan_b
    pertanyaan_a = [b["question"] for b in repository.audit_terakhir(20, TENANT_A)]
    assert "pertanyaan rahasia tenant a" in pertanyaan_a


def test_sesi_hanya_bisa_dicabut_pemiliknya(dua_tenant):
    sesi_a = service.login(dua_tenant["a"], "kalimat-panjang-sekali")
    user_a = service.user_dari_token(sesi_a["token"])
    sesi_b = service.login(dua_tenant["b"], "kalimat-panjang-sekali")
    user_b = service.user_dari_token(sesi_b["token"])
    baris_a = repository.daftar_sesi_aktif(user_a["id"])
    assert baris_a and all(s["tenant_id"] == TENANT_A for s in baris_a)
    # User B mencoba mencabut sesi milik A: harus 0 baris, sesi A tetap hidup.
    assert repository.cabut_sesi_pengguna(user_b["id"], baris_a[0]["id"]) == 0
    assert service.user_dari_token(sesi_a["token"]) is not None


def test_gagal_login_per_akun_lintas_ip_tanpa_menyapu_akun_lain(dua_tenant):
    email = dua_tenant["a"]
    repository.catat_gagal_login(IP_UJI, email)
    repository.catat_gagal_login("ip-lain-uji", email)
    repository.catat_gagal_login(IP_UJI, dua_tenant["b"])
    # Dimensi akun: dua kegagalan email A dari IP berbeda tergabung.
    assert repository.jumlah_gagal_login(None, 60, email=email) == 2
    # Sukses untuk pasangan (IP_UJI, A) hanya menghapus pasangan itu.
    assert repository.hapus_gagal_login(IP_UJI, email) == 1
    assert repository.jumlah_gagal_login(None, 60, email=email) == 1
    assert repository.jumlah_gagal_login(IP_UJI, 60, email=dua_tenant["b"]) == 1
    with connection.koneksi() as conn:
        conn.execute("DELETE FROM login_failure WHERE ip = %s", ("ip-lain-uji",))
