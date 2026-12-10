"""Uji unit artefak outbound. Tanpa database dan tanpa jaringan internet."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from pypdf import PdfReader

from onprem_ai import settings
from onprem_ai.db import repository
from onprem_ai.outbound import appointment, executor, quotation, webhook

PENAWARAN = {
    "pelanggan": {"nama": "Toko Sumber Makmur", "kontak": "0812-0000-1111"},
    "items": [
        {"nama": "PVC Board 12 mm", "qty": 2, "satuan": "lembar", "harga": 225000},
        {"nama": "Cat Pelapis 4 kg", "qty": 1, "satuan": "kaleng", "harga": 138000},
    ],
    "diskon": 38000,
    "catatan": "Harga berlaku 14 hari.",
}


def test_validasi_penawaran_menghitung_total():
    data = quotation.validasi_penawaran(PENAWARAN)
    assert data["subtotal"] == 588000
    assert data["total"] == 550000
    assert data["items"][0]["jumlah"] == 450000
    assert data["pelanggan"]["nama"] == "Toko Sumber Makmur"


@pytest.mark.parametrize(
    "ubah, pesan",
    [
        ({"items": []}, "minimal satu"),
        ({"items": [{"nama": "X", "qty": True, "harga": 10}]}, "qty"),
        ({"items": [{"nama": "X", "qty": 1, "harga": -1}]}, "harga"),
        ({"diskon": 99999999}, "diskon"),
        ({"pelanggan": {"nama": "  "}}, "nama"),
    ],
)
def test_validasi_penawaran_menolak_input_salah(ubah, pesan):
    payload = {**PENAWARAN, **ubah}
    with pytest.raises(ValueError, match=pesan):
        quotation.validasi_penawaran(payload)


def test_pdf_penawaran_dibuat_lokal(tmp_path):
    data = quotation.validasi_penawaran(PENAWARAN)
    path = tmp_path / "penawaran.pdf"
    meta = quotation.buat_pdf_penawaran(
        data, path, nomor="QUO-20261210-000001", tanggal="10-12-2026"
    )
    assert path.read_bytes().startswith(b"%PDF")
    assert meta["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    teks = PdfReader(str(path)).pages[0].extract_text()
    assert "QUO-20261210-000001" in teks
    assert "PVC Board 12 mm" in teks
    assert "Rp 550.000" in teks


def _jadwal(**ubah):
    mulai = datetime.now(UTC) + timedelta(days=1)
    payload = {
        "pelanggan": {"nama": "Toko Sumber Makmur", "kontak": "0812"},
        "mulai": mulai.isoformat(),
        "durasi_menit": 45,
        "lokasi": "Jl. Raya No. 1",
        "catatan": "Bawa sampel, katalog; dan brosur",
    }
    payload.update(ubah)
    return payload


def test_validasi_jadwal_menolak_tanpa_zona_waktu():
    with pytest.raises(ValueError, match="zona waktu"):
        appointment.validasi_jadwal(_jadwal(mulai="2030-01-01T10:00:00"))


def test_validasi_jadwal_menolak_masa_lalu():
    lampau = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    with pytest.raises(ValueError, match="masa depan"):
        appointment.validasi_jadwal(_jadwal(mulai=lampau))


def test_validasi_jadwal_menolak_durasi_aneh():
    with pytest.raises(ValueError, match="durasi_menit"):
        appointment.validasi_jadwal(_jadwal(durasi_menit=1))
    with pytest.raises(ValueError, match="durasi_menit"):
        appointment.validasi_jadwal(_jadwal(durasi_menit=1000))


def test_ics_escaping_dan_baris_terlipat(tmp_path):
    data = appointment.validasi_jadwal(
        _jadwal(catatan="Baris satu\nBaris dua, dengan koma; dan titik koma")
    )
    path = tmp_path / "kunjungan.ics"
    meta = appointment.buat_ics(data, path, action_id=7)
    isi = path.read_bytes().decode("utf-8")
    assert isi.startswith("BEGIN:VCALENDAR\r\n")
    assert "UID:aksi-7@onprem-ai.local" in isi
    assert "SUMMARY:Kunjungan Toko Sumber Makmur" in isi
    assert "\\n" in isi and "\\," in isi and "\\;" in isi
    assert meta["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    for baris in isi.split("\r\n"):
        assert len(baris.encode("utf-8")) <= 76


def test_webhook_menolak_konfigurasi_tidak_aman(monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_WEBHOOK_ALLOWLIST", "")
    with pytest.raises(webhook.WebhookDitolak, match="ALLOWLIST"):
        webhook.validasi_url("https://crm.contoh.id/hook")

    monkeypatch.setattr(settings, "OUTBOUND_WEBHOOK_ALLOWLIST", "https://crm.contoh.id")
    with pytest.raises(webhook.WebhookDitolak, match="http hanya"):
        webhook.validasi_url("http://crm.contoh.id/hook")
    with pytest.raises(webhook.WebhookDitolak, match="allowlist"):
        webhook.validasi_url("https://lain.contoh.id/hook")
    with pytest.raises(webhook.WebhookDitolak, match="kredensial"):
        webhook.validasi_url("https://user:rahasia@crm.contoh.id/hook")
    with pytest.raises(webhook.WebhookDitolak, match="fragment"):
        webhook.validasi_url("https://crm.contoh.id/hook#x")


def test_webhook_butuh_secret(monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_WEBHOOK_ALLOWLIST", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "OUTBOUND_WEBHOOK_SECRET", "pendek")
    with pytest.raises(webhook.WebhookDitolak, match="SECRET"):
        webhook.validasi_webhook(
            {"url": "http://127.0.0.1:9/hook", "event": "lead.created"}
        )


def test_tanda_tangan_hmac_stabil():
    body = b'{"action_id":1}'
    tanda = webhook.tanda_tangan("rahasia-panjang-sekali", 1700000000, body)
    manual = hmac.new(
        b"rahasia-panjang-sekali",
        b"1700000000." + body,
        hashlib.sha256,
    ).hexdigest()
    assert tanda == manual


class _Penerima(BaseHTTPRequestHandler):
    body = b""
    headers = {}

    def do_POST(self):  # noqa: N802
        panjang = int(self.headers.get("content-length", "0"))
        type(self).body = self.rfile.read(panjang)
        type(self).headers = dict(self.headers)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def test_kirim_webhook_ke_loopback_bertanda_tangan(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), _Penerima)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    monkeypatch.setattr(
        settings, "OUTBOUND_WEBHOOK_ALLOWLIST", f"http://127.0.0.1:{port}"
    )
    monkeypatch.setattr(settings, "OUTBOUND_WEBHOOK_SECRET", "rahasia-panjang-sekali")
    try:
        hasil = webhook.kirim_webhook(
            {
                "url": f"http://127.0.0.1:{port}/hook",
                "event": "lead.created",
                "data": {"lead_id": 5},
            },
            action_id=9,
            timeout=5,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert hasil["status"] == 200
    assert hasil["idempotency_key"] == "aksi-9"
    assert _Penerima.headers["X-Onprem-Idempotency-Key"] == "aksi-9"
    assert _Penerima.headers["X-Onprem-Event"] == "lead.created"
    timestamp = _Penerima.headers["X-Onprem-Timestamp"]
    harapan = webhook.tanda_tangan("rahasia-panjang-sekali", timestamp, _Penerima.body)
    assert _Penerima.headers["X-Onprem-Signature"] == f"sha256={harapan}"
    assert json.loads(_Penerima.body)["data"] == {"lead_id": 5}


def test_executor_menolak_aksi_belum_disetujui():
    with pytest.raises(ValueError, match="approved"):
        executor.eksekusi(
            {"id": 1, "action_type": "buat_penawaran", "status": "pending"}
        )


def test_executor_aksi_selesai_tidak_diulang():
    hasil = executor.eksekusi(
        {
            "id": 1,
            "action_type": "buat_penawaran",
            "status": "approved",
            "executed_at": datetime.now(UTC),
            "execution_note": "sudah",
        }
    )
    assert hasil["status"] == "sudah_dieksekusi"


def test_executor_penawaran_idempoten(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_DIR", tmp_path)
    aksi = {
        "id": 3,
        "action_type": "buat_penawaran",
        "status": "approved",
        "payload": PENAWARAN,
    }
    catatan = []
    monkeypatch.setattr(repository, "ambil_penawaran", lambda action_id: None)
    monkeypatch.setattr(
        repository,
        "simpan_penawaran",
        lambda action_id, nomor, nama, kontak, items, sub, disk, total, path, sha, by: {
            "nomor": nomor,
            "file_path": path,
            "sha256": sha,
            "total": total,
        },
    )
    monkeypatch.setattr(
        repository,
        "tandai_aksi_tereksekusi",
        lambda action_id, note: catatan.append((action_id, note)),
    )

    hasil = executor.eksekusi(aksi, {"email": "admin@local"})
    assert hasil["status"] == "executed"
    assert (
        hasil["artefak"]["nomor"]
        == "QUO-" + datetime.now(UTC).strftime("%Y%m%d") + "-000003"
    )
    assert (tmp_path / "penawaran-3.pdf").is_file()
    assert catatan and "penawaran" in catatan[0][1]

    monkeypatch.setattr(
        repository,
        "ambil_penawaran",
        lambda action_id: {
            "nomor": "QUO-20261210-000003",
            "file_path": "lama.pdf",
            "sha256": "x" * 64,
            "total": 550000,
        },
    )
    ulang = executor.eksekusi(aksi, {"email": "admin@local"})
    assert ulang["status"] == "idempoten"
    assert ulang["artefak"]["nomor"] == "QUO-20261210-000003"


def test_executor_mencatat_kegagalan(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_DIR", tmp_path)
    gagal = []
    monkeypatch.setattr(repository, "ambil_penawaran", lambda action_id: None)
    monkeypatch.setattr(
        quotation,
        "buat_pdf_penawaran",
        lambda *a, **k: (_ for _ in ()).throw(ValueError("disk penuh")),
    )
    monkeypatch.setattr(
        repository,
        "catat_eksekusi_gagal",
        lambda action_id, note: gagal.append((action_id, note)),
    )
    hasil = executor.eksekusi(
        {
            "id": 4,
            "action_type": "buat_penawaran",
            "status": "approved",
            "payload": PENAWARAN,
        }
    )
    assert hasil["status"] == "gagal"
    assert "disk penuh" in hasil["alasan"]
    assert gagal and gagal[0][0] == 4
