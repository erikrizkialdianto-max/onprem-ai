"""Uji tool MCP tanpa database, Qdrant, atau model nyata."""

import pytest

from onprem_ai import settings
from onprem_ai.auth import service as auth
from onprem_ai.db import repository
from onprem_ai.mcp_server import (
    classify_lead_or_message,
    propose_automated_action,
    search_internal_sop,
)
from onprem_ai.rag import acl, answer

ADMIN = {
    "id": 1,
    "email": "admin@onprem.local",
    "role": "admin",
    "tier": acl.RESTRICTED,
    "expires_at": "2026-12-10T12:00:00+00:00",
}
PUBLIK = {
    "id": 2,
    "email": "publik@onprem.local",
    "role": "public",
    "tier": acl.PUBLIC,
    "expires_at": "2026-12-10T12:00:00+00:00",
}
TERBATAS = {
    "id": 3,
    "email": "staf@onprem.local",
    "role": "restricted",
    "tier": acl.RESTRICTED,
    "expires_at": "2026-12-10T12:00:00+00:00",
}


@pytest.fixture(autouse=True)
def _pulihkan_tier(monkeypatch):
    from onprem_ai import mcp_server
    from onprem_ai.ratelimit import TokenBucket

    # Tes tidak boleh menyentuh tabel rate_limit_bucket: pakai bucket memori.
    monkeypatch.setattr(
        mcp_server,
        "_pembatas",
        TokenBucket(settings.MCP_RATE_PER_MINUTE, settings.MCP_RATE_BURST),
    )
    asli = acl.tier_map()
    yield
    acl.set_tier_map(asli)


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://uji/onprem")
    monkeypatch.setattr(repository, "dokumen_tier", lambda: {})


def test_tanpa_database_ditolak(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "")
    hasil = search_internal_sop("Apa itu PVC Board?", "token")
    assert hasil["ok"] is False
    assert "DATABASE_URL" in hasil["error"]


def test_token_kosong_ditolak(database):
    hasil = search_internal_sop("Apa itu PVC Board?", "  ")
    assert hasil["ok"] is False
    assert "Token wajib" in hasil["error"]


def test_token_tidak_valid_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: None)
    hasil = search_internal_sop("Apa itu PVC Board?", "token-palsu")
    assert hasil["ok"] is False
    assert "tidak valid" in hasil["error"]


def test_search_meneruskan_tier_dan_channel(database, monkeypatch):
    dipanggil = {}

    def ask_tiruan(pertanyaan, **kwargs):
        dipanggil["pertanyaan"] = pertanyaan
        dipanggil.update(kwargs)
        return {
            "ok": True,
            "ditolak": False,
            "alasan": None,
            "jawaban": "Papan PVC.",
            "sitasi": [{"sumber": "produk.md"}],
            "skor_teratas": 0.9,
            "user_tier": acl.PUBLIC,
            "backend": "qdrant",
            "diredaksi": 0,
            "latency_ms": 12,
        }

    monkeypatch.setattr(auth, "user_dari_token", lambda _token: PUBLIK)
    monkeypatch.setattr(answer, "ask", ask_tiruan)

    hasil = search_internal_sop("Apa itu PVC Board?", "token", k=6)

    assert hasil["ok"] is True
    assert hasil["tool"] == "search_internal_sop"
    assert hasil["jawaban"] == "Papan PVC."
    assert dipanggil["pertanyaan"] == "Apa itu PVC Board?"
    assert dipanggil["user_tier"] == acl.PUBLIC
    assert dipanggil["pengguna"] is PUBLIK
    assert dipanggil["channel"] == "mcp"
    assert dipanggil["k"] == 6


def test_search_k_di_luar_batas_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: PUBLIK)
    assert search_internal_sop("Apa itu PVC Board?", "token", k=0)["ok"] is False
    assert search_internal_sop("Apa itu PVC Board?", "token", k=11)["ok"] is False


def test_search_infrastruktur_gagal_dilaporkan(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: ADMIN)

    def meledak(*_args, **_kwargs):
        raise RuntimeError("Qdrant belum siap")

    monkeypatch.setattr(answer, "ask", meledak)
    hasil = search_internal_sop("Apa itu PVC Board?", "token")
    assert hasil["ok"] is False
    assert "Qdrant" in hasil["error"]


def test_klasifikasi_memakai_model_lokal(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: TERBATAS)
    monkeypatch.setattr(
        "onprem_ai.mcp_server.nlp.klasifikasi",
        lambda teks: {
            "label": "harga",
            "confidence": 0.81,
            "probabilities": {"harga": 0.81},
        },
    )
    hasil = classify_lead_or_message("Boleh kurang sedikit harganya?", "token")
    assert hasil["ok"] is True
    assert hasil["label"] == "harga"
    assert hasil["oleh"] == TERBATAS["email"]


def test_klasifikasi_model_belum_ada(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: ADMIN)

    def belum_ada(_teks):
        raise FileNotFoundError("Model NLP belum ada")

    monkeypatch.setattr("onprem_ai.mcp_server.nlp.klasifikasi", belum_ada)
    hasil = classify_lead_or_message("Boleh kurang?", "token")
    assert hasil["ok"] is False
    assert "Model NLP" in hasil["error"]


def test_aksi_deviasi_tersembunyi_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: PUBLIK)
    monkeypatch.setattr(
        repository,
        "dokumen_tier",
        lambda: {"kebijakan_keamanan.md": acl.RESTRICTED},
    )
    monkeypatch.setattr(
        repository,
        "ambil_deviasi",
        lambda _id: {
            "id": 7,
            "owner_email": "staf@onprem.local",
            "source_file": "kebijakan_keamanan.md",
            "status": "open",
        },
    )

    hasil = propose_automated_action("tutup_deviasi", "7", "sudah beres", "token")
    assert hasil["ok"] is False
    assert "Tidak boleh" in hasil["error"]


def test_aksi_deviasi_bukan_pemilik_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: TERBATAS)
    monkeypatch.setattr(
        repository,
        "ambil_deviasi",
        lambda _id: {
            "id": 7,
            "owner_email": "orang-lain@onprem.local",
            "source_file": "produk.md",
            "status": "open",
        },
    )

    hasil = propose_automated_action("tutup_deviasi", "7", "sudah beres", "token")
    assert hasil["ok"] is False
    assert "pemilik" in hasil["error"]


def test_aksi_deviasi_admin_membuat_pending(database, monkeypatch):
    dipanggil = {}

    def buat_tiruan(requested_by, action_type, payload, reason):
        dipanggil.update(
            requested_by=requested_by,
            action_type=action_type,
            payload=payload,
            reason=reason,
        )
        return {
            "id": 11,
            "requested_by": requested_by,
            "action_type": action_type,
            "payload": payload,
            "reason": reason,
            "status": "pending",
        }

    monkeypatch.setattr(auth, "user_dari_token", lambda _token: ADMIN)
    monkeypatch.setattr(
        repository,
        "ambil_deviasi",
        lambda _id: {
            "id": 7,
            "owner_email": "staf@onprem.local",
            "source_file": "produk.md",
            "status": "open",
        },
    )
    monkeypatch.setattr(repository, "buat_action_request", buat_tiruan)

    hasil = propose_automated_action("tutup_deviasi", "7", "sudah beres", "token")

    assert hasil["ok"] is True
    assert hasil["aksi"]["status"] == "pending"
    assert "Belum dieksekusi" in hasil["catatan"]
    assert dipanggil["requested_by"] == ADMIN["email"]
    assert dipanggil["payload"] == {"deviation_id": 7}
    assert dipanggil["reason"] == "sudah beres"


def test_aksi_generik_memakai_target_id(database, monkeypatch):
    dipanggil = {}

    def buat_tiruan(requested_by, action_type, payload, reason):
        dipanggil.update(action_type=action_type, payload=payload)
        return {"id": 12, "status": "pending"}

    monkeypatch.setattr(auth, "user_dari_token", lambda _token: TERBATAS)
    monkeypatch.setattr(repository, "buat_action_request", buat_tiruan)

    hasil = propose_automated_action("kirim_email", "LEAD-42", "follow up", "token")

    assert hasil["ok"] is True
    assert dipanggil["action_type"] == "kirim_email"
    assert dipanggil["payload"] == {"target_id": "LEAD-42"}


def test_aksi_target_bukan_integer_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: ADMIN)
    hasil = propose_automated_action("tutup_deviasi", "dev-7", "selesai", "token")
    assert hasil["ok"] is False
    assert "integer" in hasil["error"]


def test_aksi_deviasi_resolved_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: ADMIN)
    monkeypatch.setattr(
        repository,
        "ambil_deviasi",
        lambda _id: {
            "id": 7,
            "owner_email": "staf@onprem.local",
            "source_file": "produk.md",
            "status": "resolved",
        },
    )
    hasil = propose_automated_action("tutup_deviasi", "7", "selesai", "token")
    assert hasil["ok"] is False
    assert "resolved" in hasil["error"]


def test_aksi_outbound_memvalidasi_dan_menyimpan_payload(database, monkeypatch):
    dipanggil = {}

    def buat_tiruan(requested_by, action_type, payload, reason):
        dipanggil.update(action_type=action_type, payload=payload)
        return {"id": 13, "status": "pending"}

    monkeypatch.setattr(auth, "user_dari_token", lambda _token: TERBATAS)
    monkeypatch.setattr(repository, "buat_action_request", buat_tiruan)

    payload = {
        "pelanggan": {"nama": "Toko Sumber Makmur"},
        "items": [{"nama": "PVC Board 12 mm", "qty": 2, "harga": 225000}],
    }
    hasil = propose_automated_action(
        "buat_penawaran", "lead-42", "Toko minta penawaran", "token", payload=payload
    )

    assert hasil["ok"] is True
    assert dipanggil["action_type"] == "buat_penawaran"
    assert dipanggil["payload"] == payload


def test_aksi_outbound_tanpa_payload_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: TERBATAS)
    hasil = propose_automated_action(
        "buat_penawaran", "lead-42", "Toko minta penawaran", "token"
    )
    assert hasil["ok"] is False
    assert "payload wajib" in hasil["error"]


def test_aksi_outbound_payload_salah_ditolak(database, monkeypatch):
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: TERBATAS)
    monkeypatch.setattr(
        repository,
        "buat_action_request",
        lambda *a, **k: pytest.fail("payload salah tidak boleh masuk antrean"),
    )
    hasil = propose_automated_action(
        "buat_penawaran",
        "lead-42",
        "Toko minta penawaran",
        "token",
        payload={"items": []},
    )
    assert hasil["ok"] is False
    assert "minimal satu" in hasil["error"]


def test_main_menolak_tanpa_database(monkeypatch):
    from onprem_ai import mcp_server

    monkeypatch.setattr(settings, "DATABASE_URL", "")
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        mcp_server.main()


def test_main_menolak_database_mati(monkeypatch):
    from onprem_ai import mcp_server

    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://uji/onprem")
    monkeypatch.setattr(mcp_server.connection, "sehat", lambda: False)
    with pytest.raises(SystemExit, match="tidak bisa dihubungi"):
        mcp_server.main()


def test_rate_limit_menolak_permintaan_beruntun(database, monkeypatch):
    from onprem_ai import mcp_server
    from onprem_ai.ratelimit import TokenBucket

    monkeypatch.setattr(mcp_server, "_pembatas", TokenBucket(0.001, 1))
    monkeypatch.setattr(auth, "user_dari_token", lambda _token: ADMIN)

    pertama = search_internal_sop("Apa itu PVC Board?", "token")
    kedua = search_internal_sop("Apa itu PVC Board?", "token")

    # Panggilan pertama lolos batas lalu gagal di lapisan berikutnya
    # (Qdrant/DB tiruan), yang penting bukan pesan rate limit.
    assert "Terlalu banyak" not in pertama.get("error", "")
    assert kedua["ok"] is False
    assert "Terlalu banyak" in kedua["error"]


def test_main_transport_http_meneruskan_host_port(monkeypatch):
    from types import SimpleNamespace

    from onprem_ai import mcp_server

    dipanggil = {}
    tiruan = SimpleNamespace(
        run=lambda transport, **kwargs: dipanggil.update(transport=transport, **kwargs)
    )
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://uji/onprem")
    monkeypatch.setattr(mcp_server.connection, "sehat", lambda: True)
    monkeypatch.setattr(mcp_server.repository, "dokumen_tier", lambda: {})
    monkeypatch.setattr(mcp_server, "mcp", tiruan)
    monkeypatch.setattr(mcp_server.store, "tutup", lambda: dipanggil.update(tutup=True))

    mcp_server.main(
        ["--transport", "streamable-http", "--host", "0.0.0.0", "--port", "9999"]
    )

    assert dipanggil["transport"] == "streamable-http"
    assert dipanggil["host"] == "0.0.0.0"
    assert dipanggil["port"] == 9999
    assert dipanggil["tutup"] is True


def test_main_menutup_qdrant_setelah_keluar(monkeypatch):
    from types import SimpleNamespace

    from onprem_ai import mcp_server

    dipanggil = {}
    tiruan = SimpleNamespace(
        run=lambda transport: dipanggil.update(transport=transport)
    )
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://uji/onprem")
    monkeypatch.setattr(mcp_server.connection, "sehat", lambda: True)
    monkeypatch.setattr(mcp_server.repository, "dokumen_tier", lambda: {})
    monkeypatch.setattr(mcp_server, "mcp", tiruan)
    monkeypatch.setattr(mcp_server.store, "tutup", lambda: dipanggil.update(tutup=True))

    mcp_server.main()

    assert dipanggil["transport"] == "stdio"
    assert dipanggil["tutup"] is True
