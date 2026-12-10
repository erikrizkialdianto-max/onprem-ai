"""Penjadwalan kunjungan lokal + berkas kalender .ics (RFC 5545)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

MAKS_DURASI = 480
MIN_DURASI = 15


def _teks(nilai, nama, maks=300, wajib=False):
    if nilai is None:
        nilai = ""
    if not isinstance(nilai, str):
        raise ValueError(f"{nama} wajib berupa teks.")
    nilai = nilai.strip()
    if wajib and not nilai:
        raise ValueError(f"{nama} wajib diisi.")
    if len(nilai) > maks:
        raise ValueError(f"{nama} maksimal {maks} karakter.")
    return nilai


def _waktu(nilai, nama):
    if not isinstance(nilai, str) or not nilai.strip():
        raise ValueError(f"{nama} wajib berupa tanggal ISO-8601.")
    try:
        waktu = datetime.fromisoformat(nilai.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{nama} tidak valid: {nilai!r}") from exc
    if waktu.tzinfo is None:
        raise ValueError(f"{nama} wajib menyertakan zona waktu, mis. +07:00.")
    return waktu.astimezone(UTC)


def validasi_jadwal(payload, sekarang=None):
    """Validasi payload kunjungan. Raise ValueError bila tidak layak."""
    if not isinstance(payload, dict):
        raise ValueError("payload jadwal wajib berupa objek.")

    data_pelanggan = payload.get("pelanggan") or {}
    if not isinstance(data_pelanggan, dict):
        raise ValueError("pelanggan wajib berupa objek.")
    nama = _teks(
        data_pelanggan.get("nama") or payload.get("pelanggan_nama"),
        "pelanggan.nama",
        maks=200,
        wajib=True,
    )
    kontak = _teks(
        data_pelanggan.get("kontak") or payload.get("pelanggan_kontak"),
        "pelanggan.kontak",
        maks=200,
    )
    mulai = _waktu(payload.get("mulai"), "mulai")

    durasi = payload.get("durasi_menit", 60)
    if isinstance(durasi, bool) or not isinstance(durasi, int):
        raise ValueError("durasi_menit wajib berupa integer.")
    if not MIN_DURASI <= durasi <= MAKS_DURASI:
        raise ValueError(
            f"durasi_menit harus antara {MIN_DURASI} dan {MAKS_DURASI} menit."
        )

    sekarang = sekarang or datetime.now(UTC)
    if mulai <= sekarang:
        raise ValueError("mulai harus di masa depan.")

    return {
        "pelanggan": {"nama": nama, "kontak": kontak},
        "mulai": mulai,
        "selesai": mulai + timedelta(minutes=durasi),
        "lokasi": _teks(payload.get("lokasi"), "lokasi", maks=300),
        "catatan": _teks(payload.get("catatan"), "catatan", maks=1000),
    }


def _escape(nilai):
    return (
        str(nilai)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _lipat(baris):
    """Lipat baris pada 75 oktet; lanjutan diawali satu spasi."""
    hasil = []
    sisa = baris
    batas = 75
    while len(sisa.encode("utf-8")) > batas:
        potong = ""
        for karakter in sisa:
            if len((potong + karakter).encode("utf-8")) > batas:
                break
            potong += karakter
        if not potong:  # karakter tunggal > batas (jarang)
            potong = sisa[0]
        hasil.append(potong)
        sisa = " " + sisa[len(potong) :]
        batas = 75
    hasil.append(sisa)
    return hasil


def buat_ics(jadwal, path, *, action_id, sekarang=None):
    """Tulis berkas .ics dan kembalikan metadata artefak."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sekarang = (sekarang or datetime.now(UTC)).astimezone(UTC)
    format_utc = "%Y%m%dT%H%M%SZ"

    baris = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//onprem-ai//Penjadwalan//ID",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:aksi-{action_id}@onprem-ai.local",
        f"DTSTAMP:{sekarang.strftime(format_utc)}",
        f"DTSTART:{jadwal['mulai'].strftime(format_utc)}",
        f"DTEND:{jadwal['selesai'].strftime(format_utc)}",
        f"SUMMARY:{_escape('Kunjungan ' + jadwal['pelanggan']['nama'])}",
    ]
    if jadwal["lokasi"]:
        baris.append(f"LOCATION:{_escape(jadwal['lokasi'])}")
    keterangan = [
        f"Aksi #{action_id} disetujui lewat onprem-ai.",
        f"Kontak: {jadwal['pelanggan']['kontak'] or '-'}",
    ]
    if jadwal["catatan"]:
        keterangan.append(f"Catatan: {jadwal['catatan']}")
    baris.extend(
        [
            "DESCRIPTION:" + _escape(" | ".join(keterangan)),
            "STATUS:CONFIRMED",
            f"X-ONPREM-ACTION-ID:{action_id}",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )

    isi = "\r\n".join(baris_final for x in baris for baris_final in _lipat(x))
    path.write_bytes((isi + "\r\n").encode("utf-8"))
    data = path.read_bytes()
    return {
        "path": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "ukuran": len(data),
    }
