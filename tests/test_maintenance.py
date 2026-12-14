"""Uji retensi audit tanpa database."""

from contextlib import contextmanager
from datetime import UTC, datetime

from onprem_ai import maintenance


class Cursor:
    rowcount = 7


class Conn:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params):
        self.calls.append((sql, params))
        if sql.startswith("SELECT"):
            return self
        return Cursor()

    def fetchone(self):
        return {"jumlah": 7}


def _connect(conn):
    @contextmanager
    def connect():
        yield conn

    return connect


def test_batas_retensi_menghitung_hari_dengan_benar():
    now = datetime(2026, 12, 14, tzinfo=UTC)
    assert maintenance.batas_retensi(30, now).isoformat() == (
        "2026-11-14T00:00:00+00:00"
    )


def test_retensi_default_hanya_menghitung():
    conn = Conn()
    hasil = maintenance.bersihkan_audit(365, connect=_connect(conn))
    assert hasil["kandidat"] == 7
    assert hasil["terhapus"] == 0
    assert hasil["diterapkan"] is False
    assert len(conn.calls) == 1
    assert conn.calls[0][0].startswith("SELECT")


def test_retensi_apply_menghapus_dan_bisa_per_tenant():
    conn = Conn()
    hasil = maintenance.bersihkan_audit(
        30, apply=True, tenant_id="tenant-a", connect=_connect(conn)
    )
    assert hasil["terhapus"] == 7
    assert hasil["tenant_id"] == "tenant-a"
    assert conn.calls[1][0].startswith("DELETE")
    assert "tenant-a" in conn.calls[1][1]
