"""
Uji integrasi outbound: approval admin -> artefak nyata di disk/DB.

Dilewati otomatis kalau DATABASE_URL kosong atau database tidak bisa dihubungi.
Jalankan:  python -m pytest -m integration -v
"""

from __future__ import annotations

import hashlib
import threading
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from pypdf import PdfReader

from onprem_ai import settings
from onprem_ai.auth import service
from onprem_ai.db import connection, repository
from onprem_ai.outbound import executor

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def butuh_database():
    if not settings.DATABASE_URL or not connection.sehat():
        pytest.skip(
            f"PostgreSQL tidak tersedia ({settings.DATABASE_URL or 'DATABASE_URL kosong'})"
        )


@pytest.fixture
def akun():
    staf = f"uji-staf-{uuid.uuid4().hex[:8]}@onprem.local"
    admin2 = f"uji-admin2-{uuid.uuid4().hex[:8]}@onprem.local"
    service.buat_user(staf, "kalimat-panjang-sekali", "restricted")
    service.buat_user(admin2, "kalimat-panjang-sekali", "admin")
    yield {
        "staf": staf,
        "admin2": {"email": admin2, "role": "admin"},
    }
    with connection.koneksi() as conn:
        conn.execute("DELETE FROM action_request WHERE requested_by = %s", (staf,))
        conn.execute(
            "DELETE FROM app_user WHERE email = ANY(%s)",
            ([staf, admin2],),
        )


def _ajukan_dan_setujui(akun, action_type, payload):
    aksi = repository.buat_action_request(
        akun["staf"], action_type, payload, "Uji integrasi outbound."
    )
    hasil = repository.putuskan_action_request(
        aksi["id"], "approved", akun["admin2"], "Setuju untuk uji."
    )
    assert hasil["status"] == "approved"
    assert hasil["eksekusi"] is None  # outbound tidak jalan di transaksi approval
    return hasil


def test_penawaran_pdf_dibuat_dan_idempoten(akun, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_DIR", tmp_path / "outbound")
    hasil = _ajukan_dan_setujui(
        akun,
        "buat_penawaran",
        {
            "pelanggan": {"nama": "Toko Sumber Makmur", "kontak": "0812"},
            "items": [
                {"nama": "PVC Board 12 mm", "qty": 2, "harga": 225000},
            ],
            "diskon": 50000,
        },
    )

    eksekusi = executor.eksekusi(hasil, akun["admin2"])
    assert eksekusi["status"] == "executed"
    assert eksekusi["artefak"]["total"] == 400000

    segar = repository.ambil_action_request(hasil["id"])
    assert segar["executed_at"] is not None
    assert "penawaran" in segar["execution_note"]

    penawaran = repository.ambil_penawaran(hasil["id"])
    path = tmp_path / "outbound" / f"penawaran-{hasil['id']}.pdf"
    assert path.is_file()
    assert penawaran["file_path"] == str(path)
    assert penawaran["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    teks = PdfReader(str(path)).pages[0].extract_text()
    assert penawaran["nomor"] in teks

    # Baris lama (executed_at belum terbaca di dict ini) meniru retry setelah
    # artefak tersimpan tetapi sebelum penandaan selesai.
    ulang = executor.eksekusi(hasil, akun["admin2"])
    assert ulang["status"] == "idempoten"
    assert repository.ambil_penawaran(hasil["id"])["id"] == penawaran["id"]
    with connection.koneksi() as conn:
        jumlah = conn.execute(
            "SELECT count(*) AS n FROM quotation WHERE action_id = %s",
            (hasil["id"],),
        ).fetchone()["n"]
    assert jumlah == 1


def test_slot_kunjungan_unik_dan_ics_dibuat(akun, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_DIR", tmp_path / "outbound")
    mulai = datetime.now(UTC) + timedelta(days=2, seconds=uuid.uuid4().int % 100000)
    payload = {
        "pelanggan": {"nama": "Toko Sumber Makmur", "kontak": "0812"},
        "mulai": mulai.isoformat(),
        "durasi_menit": 60,
        "lokasi": "Jl. Raya No. 1",
    }

    pertama = _ajukan_dan_setujui(akun, "jadwalkan_kunjungan", payload)
    eksekusi = executor.eksekusi(pertama, akun["admin2"])
    assert eksekusi["status"] == "executed"
    jadwal = repository.ambil_jadwal(pertama["id"])
    path = tmp_path / "outbound" / f"kunjungan-{pertama['id']}.ics"
    assert path.is_file()
    assert b"BEGIN:VCALENDAR" in path.read_bytes()
    assert jadwal["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()

    kedua = _ajukan_dan_setujui(akun, "jadwalkan_kunjungan", payload)
    bentrok = executor.eksekusi(kedua, akun["admin2"])
    assert bentrok["status"] == "gagal"
    assert "sudah dipakai" in bentrok["alasan"]
    assert repository.ambil_jadwal(kedua["id"]) is None
    assert repository.ambil_action_request(kedua["id"])["executed_at"] is None


class _Penerima(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("content-length", "0")))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def test_webhook_tersimpan_sebagai_terkirim(akun, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), _Penerima)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    monkeypatch.setattr(
        settings, "OUTBOUND_WEBHOOK_ALLOWLIST", f"http://127.0.0.1:{port}"
    )
    monkeypatch.setattr(settings, "OUTBOUND_WEBHOOK_SECRET", "rahasia-panjang-sekali")
    try:
        hasil = _ajukan_dan_setujui(
            akun,
            "kirim_webhook",
            {
                "url": f"http://127.0.0.1:{port}/hook",
                "event": "lead.created",
                "data": {"lead_id": 5},
            },
        )
        eksekusi = executor.eksekusi(hasil, akun["admin2"])
    finally:
        server.shutdown()
        server.server_close()

    assert eksekusi["status"] == "executed"
    kiriman = repository.ambil_outbound(hasil["id"])
    assert kiriman["status"] == "sent"
    assert kiriman["attempts"] == 1
    assert kiriman["response_status"] == 200
    assert kiriman["idempotency_key"] == f"aksi-{hasil['id']}"
    assert kiriman["signature"]
