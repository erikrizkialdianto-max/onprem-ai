"""Uji isolasi tenant pada peta tier ACL dan payload Qdrant.

Tidak butuh database atau Qdrant yang hidup: yang diuji adalah fungsi murni
yang menentukan tier dokumen dan isi payload. Filter query Qdrant sendiri
diuji di `test_retrieval_qdrant.py`.
"""

import pytest

from onprem_ai.rag import acl, store


def test_peta_tier_per_tenant_tidak_saling_menimpa():
    try:
        acl.set_tier_map({"produk.md": "restricted"}, "tenant-a")
        acl.set_tier_map({"produk.md": "public"}, "tenant-b")

        assert acl.tier_dokumen("produk.md", "tenant-a") == "restricted"
        assert acl.tier_dokumen("produk.md", "tenant-b") == "public"
    finally:
        acl.set_tier_map({}, "tenant-a")
        acl.set_tier_map({}, "tenant-b")


def test_tenant_belum_dikenal_fail_closed():
    assert acl.tier_dokumen("produk.md", "tenant-belum-dimuat") == "restricted"
    assert acl.tier_map("tenant-belum-dimuat") == acl.STATIC_POLICY


def test_validasi_tenant_menerima_bentuk_aman():
    assert acl.validasi_tenant("tenant-a") == "tenant-a"
    assert acl.validasi_tenant("acme_01") == "acme_01"


@pytest.mark.parametrize(
    "tenant",
    ["", None, "Tenant-A", "tenant a", "tenant/a", "x" * 33],
)
def test_validasi_tenant_menolak_bentuk_tidak_aman(tenant):
    with pytest.raises(ValueError):
        acl.validasi_tenant(tenant)


def test_payload_qdrant_membawa_tenant_dan_tier_tenant():
    try:
        acl.set_tier_map({"produk.md": "restricted"}, "tenant-a")
        chunk = {
            "id": "tenant-a::produk.md::0",
            "source": "produk.md",
            "tenant_id": "tenant-a",
            "heading": "PVC Board",
            "text": "PVC Board 12 mm.",
        }

        payload = store._payload(chunk, "hash-uji")

        assert payload["tenant_id"] == "tenant-a"
        assert payload["access_tier"] == "restricted"
    finally:
        acl.set_tier_map({}, "tenant-a")


def test_payload_tanpa_tenant_jatuh_ke_default():
    chunk = {
        "id": "produk.md::0",
        "source": "produk.md",
        "heading": "PVC Board",
        "text": "PVC Board 12 mm.",
    }

    payload = store._payload(chunk, "hash-uji")

    assert payload["tenant_id"] == acl.DEFAULT_TENANT
