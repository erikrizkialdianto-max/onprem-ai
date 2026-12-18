"""Uji halaman /login: form statis publik dengan panel RBAC (tanpa DB)."""

from fastapi.testclient import TestClient

from onprem_ai.api import server


def test_halaman_login_memuat_form_dan_rbac():
    resp = TestClient(server.app, raise_server_exceptions=False).get("/login")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    isi = resp.text
    # Form login menuju endpoint yang sama dengan API.
    assert 'id="form-login"' in isi
    assert 'id="email"' in isi
    assert 'id="password"' in isi
    assert "/auth/login" in isi
    # Panel RBAC memuat keempat role.
    for role in ("public", "restricted", "approver", "admin"):
        assert role in isi
    # Tidak ada CDN/build eksternal.
    assert "http://cdn" not in isi and "https://cdn" not in isi


def test_halaman_login_publik_tanpa_token():
    resp = TestClient(server.app, raise_server_exceptions=False).get("/login")
    assert resp.status_code == 200
