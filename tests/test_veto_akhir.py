"""Uji veto akhir PostgreSQL tanpa database (logika keputusan saja)."""

import pytest

from onprem_ai import settings
from onprem_ai.db import repository
from onprem_ai.rag import acl, retrieval


def _pakai_database(monkeypatch, peta):
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://uji/onprem")
    monkeypatch.setattr(repository, "tier_dokumen_untuk", lambda sumber: dict(peta))


def test_tanpa_database_veto_dilewati(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "")
    assert acl.veto_akhir({"produk.md"}, acl.PUBLIC) is None


def test_dokumen_tidak_terdaftar_ditolak(monkeypatch):
    _pakai_database(monkeypatch, {})
    alasan = acl.veto_akhir({"dokumen-baru.md"}, acl.PUBLIC)
    assert "tidak terdaftar" in alasan


def test_tier_postgres_menolak_user_public(monkeypatch):
    _pakai_database(monkeypatch, {"produk.md": acl.RESTRICTED})
    alasan = acl.veto_akhir({"produk.md"}, acl.PUBLIC)
    assert "menolak" in alasan
    assert acl.veto_akhir({"produk.md"}, acl.RESTRICTED) is None


def test_sumber_kosong_ditolak(monkeypatch):
    _pakai_database(monkeypatch, {})
    assert "tidak ada sumber" in acl.veto_akhir(set(), acl.PUBLIC)


def test_query_gagal_fail_closed(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://uji/onprem")

    def meledak(_sumber):
        raise RuntimeError("database mati")

    monkeypatch.setattr(repository, "tier_dokumen_untuk", meledak)
    with pytest.raises(RuntimeError, match="veto akhir gagal"):
        acl.veto_akhir({"produk.md"}, acl.PUBLIC)


def test_jawab_menolak_sebelum_jawaban_disusun(monkeypatch):
    kandidat = [
        {
            "skor": 0.9,
            "overlap": 2,
            "coverage": 1.0,
            "chunk": {
                "id": "produk.md#1",
                "source": "produk.md",
                "heading": "Umum",
                "text": "Isi yang tidak boleh keluar.",
            },
        }
    ]
    monkeypatch.setattr(retrieval, "retrieve_qdrant", lambda *a, **k: kandidat)

    hasil = retrieval.jawab(
        "Apa itu PVC Board?",
        backend="qdrant",
        user_tier=acl.PUBLIC,
        veto=lambda _sumber, _tier: "ditolak oleh uji",
    )

    assert hasil["sitasi"] == []
    assert hasil["alasan"] == "ditolak oleh uji"
    assert hasil["skor_teratas"] == 0.9
