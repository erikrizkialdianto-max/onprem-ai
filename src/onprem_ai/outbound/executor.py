"""Executor aksi outbound: penawaran PDF, jadwal kunjungan, webhook keluar.

Dipanggil SETELAH approval tersimpan, bukan di dalam transaksi approval.
Alasannya: menulis file dan memanggil jaringan tidak boleh mengunci baris DB
selama timeout. Semua langkah idempoten per ``action_id`` sehingga klik
setujui dua kali atau retry manual tidak menggandakan artefak.

Batas jujur:
- PDF dan .ics dibuat lokal; tidak ada layanan cloud.
- Webhook hanya ke origin di ``OUTBOUND_WEBHOOK_ALLOWLIST`` dan ditandatangani
  HMAC-SHA256. Default mati.
- Pengiriman WhatsApp/Google Calendar langsung belum ada; webhook adalah
  adapter generik yang bisa diarahkan ke layanan tersebut bila diizinkan.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from psycopg.errors import UniqueViolation

from onprem_ai import settings
from onprem_ai.db import repository
from onprem_ai.outbound import appointment, quotation, webhook

AKSI_OUTBOUND = {"buat_penawaran", "jadwalkan_kunjungan", "kirim_webhook"}


def perlu_eksekusi(action_type):
    return action_type in AKSI_OUTBOUND


def validasi(action_type, payload):
    """Validasi payload sebelum aksi disimpan. None untuk tipe non-outbound.

    Raise ValueError bila payload tidak layak. Ini mencegah antrean berisi
    aksi yang pasti gagal saat disetujui.
    """
    if action_type == "buat_penawaran":
        return quotation.validasi_penawaran(payload)
    if action_type == "jadwalkan_kunjungan":
        return appointment.validasi_jadwal(payload)
    if action_type == "kirim_webhook":
        return webhook.validasi_webhook(payload)
    return None


def _nomor_penawaran(action_id, sekarang):
    return f"QUO-{sekarang.strftime('%Y%m%d')}-{action_id:06d}"


def _penawaran(aksi, aktor):
    action_id = aksi["id"]
    lama = repository.ambil_penawaran(action_id)
    if lama:
        return {
            "status": "idempoten",
            "action_type": aksi["action_type"],
            "artefak": {
                "jenis": "penawaran",
                "nomor": lama["nomor"],
                "path": lama["file_path"],
                "sha256": lama["sha256"],
                "total": lama["total"],
            },
        }

    data = quotation.validasi_penawaran(aksi.get("payload") or {})
    sekarang = datetime.now(UTC)
    nomor = _nomor_penawaran(action_id, sekarang)
    path = settings.OUTBOUND_DIR / f"penawaran-{action_id}.pdf"
    meta = quotation.buat_pdf_penawaran(
        data, path, nomor=nomor, tanggal=sekarang.strftime("%d-%m-%Y")
    )
    baris = repository.simpan_penawaran(
        action_id,
        nomor,
        data["pelanggan"]["nama"],
        data["pelanggan"]["kontak"],
        data["items"],
        data["subtotal"],
        data["diskon"],
        data["total"],
        meta["path"],
        meta["sha256"],
        (aktor or {}).get("email"),
    )
    return {
        "status": "executed",
        "action_type": aksi["action_type"],
        "artefak": {
            "jenis": "penawaran",
            "nomor": baris["nomor"],
            "path": baris["file_path"],
            "sha256": baris["sha256"],
            "total": baris["total"],
            "ukuran": meta["ukuran"],
        },
    }


def _jadwal(aksi, aktor):
    action_id = aksi["id"]
    lama = repository.ambil_jadwal(action_id)
    if lama:
        return {
            "status": "idempoten",
            "action_type": aksi["action_type"],
            "artefak": {
                "jenis": "jadwal",
                "path": lama["ics_path"],
                "sha256": lama["sha256"],
                "mulai": lama["mulai"].isoformat(),
                "selesai": lama["selesai"].isoformat(),
            },
        }

    data = appointment.validasi_jadwal(aksi.get("payload") or {})
    if repository.slot_terpakai(data["mulai"], aksi.get("tenant_id") or "default"):
        raise ValueError(
            f"slot {data['mulai'].isoformat()} sudah dipakai kunjungan lain"
        )
    path = settings.OUTBOUND_DIR / f"kunjungan-{action_id}.ics"
    meta = appointment.buat_ics(data, path, action_id=action_id)
    try:
        baris = repository.simpan_jadwal(
            action_id,
            data["pelanggan"]["nama"],
            data["pelanggan"]["kontak"],
            data["mulai"],
            data["selesai"],
            data["lokasi"],
            data["catatan"],
            meta["path"],
            meta["sha256"],
            (aktor or {}).get("email"),
        )
    except UniqueViolation as exc:
        raise ValueError(
            f"slot {data['mulai'].isoformat()} baru saja dipakai kunjungan lain"
        ) from exc
    return {
        "status": "executed",
        "action_type": aksi["action_type"],
        "artefak": {
            "jenis": "jadwal",
            "path": baris["ics_path"],
            "sha256": baris["sha256"],
            "mulai": baris["mulai"].isoformat(),
            "selesai": baris["selesai"].isoformat(),
        },
    }


def _webhook(aksi, aktor):
    action_id = aksi["id"]
    data = webhook.validasi_webhook(aksi.get("payload") or {})
    lama = repository.ambil_atau_buat_outbound(
        action_id, data["event"], data["url"], f"aksi-{action_id}", None
    )
    if lama["status"] == "sent":
        return {
            "status": "idempoten",
            "action_type": aksi["action_type"],
            "artefak": {
                "jenis": "webhook",
                "url": lama["url"],
                "event": lama["event"],
                "idempotency_key": lama["idempotency_key"],
                "response_status": lama["response_status"],
            },
        }

    try:
        hasil = webhook.kirim_webhook(data, action_id=action_id)
    except webhook.WebhookGagal as exc:
        repository.selesai_outbound(action_id, "failed", error=str(exc))
        raise
    repository.selesai_outbound(
        action_id,
        "sent",
        response_status=hasil["status"],
        response_body=hasil["response_body"],
        signature=hasil["signature"],
    )
    return {
        "status": "executed",
        "action_type": aksi["action_type"],
        "artefak": {
            "jenis": "webhook",
            "url": data["url"],
            "event": data["event"],
            "idempotency_key": hasil["idempotency_key"],
            "response_status": hasil["status"],
            "signature": hasil["signature"],
        },
    }


def _jalankan(aksi, aktor):
    if aksi["action_type"] == "buat_penawaran":
        return _penawaran(aksi, aktor)
    if aksi["action_type"] == "jadwalkan_kunjungan":
        return _jadwal(aksi, aktor)
    if aksi["action_type"] == "kirim_webhook":
        return _webhook(aksi, aktor)
    raise ValueError(f"aksi {aksi['action_type']!r} bukan aksi outbound")


def _catatan(hasil):
    artefak = hasil.get("artefak") or {}
    jenis = artefak.get("jenis", hasil["action_type"])
    if jenis == "penawaran":
        return f"penawaran {artefak['nomor']} dibuat ({artefak['sha256'][:12]})"
    if jenis == "jadwal":
        return f"kunjungan {artefak['mulai']} dibooking ({artefak['sha256'][:12]})"
    return f"webhook {artefak['event']} terkirim HTTP {artefak['response_status']}"


def eksekusi(aksi, aktor=None):
    """Jalankan aksi outbound yang sudah approved. Tidak pernah raise ke route.

    Hasil selalu berupa dict berstatus ``executed``, ``idempoten``,
    ``sudah_dieksekusi``, atau ``gagal``. Kegagalan dicatat di
    ``action_request.execution_note`` supaya bisa di-retry admin.
    """
    if not perlu_eksekusi(aksi.get("action_type")):
        return None
    if aksi.get("executed_at"):
        return {
            "status": "sudah_dieksekusi",
            "action_type": aksi["action_type"],
            "catatan": aksi.get("execution_note"),
        }
    if aksi.get("status") != "approved":
        raise ValueError("aksi harus approved sebelum dieksekusi")

    try:
        hasil = _jalankan(aksi, aktor)
    except (ValueError, OSError, webhook.WebhookGagal) as exc:
        alasan = f"eksekusi gagal: {exc}"
        repository.catat_eksekusi_gagal(aksi["id"], alasan)
        return {
            "status": "gagal",
            "action_type": aksi["action_type"],
            "alasan": str(exc),
        }

    if hasil["status"] == "executed":
        repository.tandai_aksi_tereksekusi(aksi["id"], _catatan(hasil))
    return hasil


def ringkas_artefak(aksi):
    """Artefak yang tersimpan untuk satu aksi, untuk respons API."""
    return {
        "penawaran": repository.ambil_penawaran(aksi["id"]),
        "jadwal": repository.ambil_jadwal(aksi["id"]),
        "webhook": repository.ambil_outbound(aksi["id"]),
    }


def payload_aman(aksi):
    """Payload yang boleh ditampilkan ulang (tanpa menyembunyikan apa pun).

    Webhook menyimpan URL tujuan, bukan secret; secret hanya dipakai untuk
    menandatangani. Karena itu payload asli aman dikembalikan apa adanya.
    """
    payload = aksi.get("payload") or {}
    if isinstance(payload, dict):
        return payload
    try:
        return json.loads(payload)
    except (TypeError, ValueError):
        return {}
