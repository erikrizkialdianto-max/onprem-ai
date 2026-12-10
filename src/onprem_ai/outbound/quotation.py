"""Pembuatan penawaran harga PDF secara lokal (tanpa layanan cloud)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

from fpdf import FPDF

from onprem_ai import settings

MAKS_ITEM = 50
MAKS_HARGA = 1_000_000_000_000
MAKS_QTY = 1_000_000


def _bulat(nilai, nama, minimum=0, maksimum=MAKS_HARGA):
    if isinstance(nilai, bool) or not isinstance(nilai, int):
        raise ValueError(f"{nama} wajib berupa integer.")
    if not minimum <= nilai <= maksimum:
        raise ValueError(f"{nama} harus antara {minimum} dan {maksimum}.")
    return nilai


def _teks(nilai, nama, maks=200, wajib=False):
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


def _pelanggan(payload):
    data = payload.get("pelanggan")
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("pelanggan wajib berupa objek.")
    return {
        "nama": _teks(
            data.get("nama") or payload.get("pelanggan_nama"),
            "pelanggan.nama",
            maks=200,
            wajib=True,
        ),
        "kontak": _teks(
            data.get("kontak") or payload.get("pelanggan_kontak"),
            "pelanggan.kontak",
            maks=200,
        ),
        "alamat": _teks(data.get("alamat"), "pelanggan.alamat", maks=500),
    }


def validasi_penawaran(payload):
    """Validasi dan normalisasi payload penawaran. Raise ValueError bila salah."""
    if not isinstance(payload, dict):
        raise ValueError("payload penawaran wajib berupa objek.")

    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("items wajib berisi minimal satu produk.")
    if len(items) > MAKS_ITEM:
        raise ValueError(f"items maksimal {MAKS_ITEM} baris.")

    bersih = []
    subtotal = 0
    for nomor, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"items[{nomor}] wajib berupa objek.")
        nama = _teks(item.get("nama"), f"items[{nomor}].nama", maks=200, wajib=True)
        satuan = _teks(item.get("satuan") or "unit", f"items[{nomor}].satuan", maks=20)
        qty = _bulat(
            item.get("qty"), f"items[{nomor}].qty", minimum=1, maksimum=MAKS_QTY
        )
        harga = _bulat(item.get("harga"), f"items[{nomor}].harga")
        jumlah = qty * harga
        if jumlah > MAKS_HARGA:
            raise ValueError(f"items[{nomor}] jumlah melebihi batas.")
        subtotal += jumlah
        bersih.append(
            {
                "nama": nama,
                "qty": qty,
                "satuan": satuan,
                "harga": harga,
                "jumlah": jumlah,
            }
        )

    diskon = _bulat(payload.get("diskon") or 0, "diskon")
    if diskon > subtotal:
        raise ValueError("diskon tidak boleh melebihi subtotal.")
    total = subtotal - diskon

    return {
        "pelanggan": _pelanggan(payload),
        "items": bersih,
        "subtotal": subtotal,
        "diskon": diskon,
        "total": total,
        "catatan": _teks(payload.get("catatan"), "catatan", maks=1000),
    }


def _rupiah(nilai):
    return "Rp " + f"{nilai:,}".replace(",", ".")


def _aman(teks):
    """Font inti PDF hanya Latin-1; ganti karakter di luar itu dengan '?'."""
    return str(teks).encode("latin-1", "replace").decode("latin-1")


def _potong(teks, batas):
    teks = _aman(teks)
    return teks if len(teks) <= batas else teks[: batas - 3] + "..."


def _tulis_kepala(pdf, nomor, tanggal):
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, _aman(settings.COMPANY_NAME), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    if settings.COMPANY_ADDRESS:
        pdf.cell(0, 5, _aman(settings.COMPANY_ADDRESS), new_x="LMARGIN", new_y="NEXT")
    if settings.COMPANY_PHONE:
        pdf.cell(0, 5, _aman(settings.COMPANY_PHONE), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_draw_color(30, 64, 110)
    pdf.set_line_width(0.6)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, "PENAWARAN HARGA", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(90, 6, f"Nomor : {nomor}")
    pdf.cell(0, 6, f"Tanggal : {tanggal}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)


def _tulis_pelanggan(pdf, pelanggan):
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Kepada:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 5, _aman(pelanggan["nama"]), new_x="LMARGIN", new_y="NEXT")
    if pelanggan["kontak"]:
        pdf.cell(0, 5, _aman(pelanggan["kontak"]), new_x="LMARGIN", new_y="NEXT")
    if pelanggan["alamat"]:
        pdf.cell(0, 5, _aman(pelanggan["alamat"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)


def _tulis_tabel(pdf, items):
    lebar = (10, 68, 14, 20, 35, 35)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_fill_color(30, 64, 110)
    pdf.set_text_color(255, 255, 255)
    for judul, w in zip(("No", "Produk", "Qty", "Satuan", "Harga", "Jumlah"), lebar):
        pdf.cell(w, 7, judul, border=1, align="C", fill=True)
    pdf.ln()
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 9)
    for nomor, item in enumerate(items, 1):
        pdf.cell(lebar[0], 7, str(nomor), border=1, align="C")
        pdf.cell(lebar[1], 7, _potong(item["nama"], 44), border=1)
        pdf.cell(lebar[2], 7, str(item["qty"]), border=1, align="C")
        pdf.cell(lebar[3], 7, _potong(item["satuan"], 12), border=1, align="C")
        pdf.cell(lebar[4], 7, _rupiah(item["harga"]), border=1, align="R")
        pdf.cell(lebar[5], 7, _rupiah(item["jumlah"]), border=1, align="R")
        pdf.ln()
    pdf.ln(4)


def _tulis_total(pdf, data):
    pdf.set_font("Helvetica", "", 10)
    for label, nilai, tebal in (
        ("Subtotal", data["subtotal"], False),
        ("Diskon", data["diskon"], False),
        ("Total", data["total"], True),
    ):
        pdf.set_font("Helvetica", "B" if tebal else "", 10)
        pdf.cell(140, 6, label, align="R")
        pdf.cell(42, 6, _rupiah(nilai), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)


def buat_pdf_penawaran(data, path, *, nomor, tanggal=None):
    """Tulis PDF satu halaman (atau lebih) dan kembalikan metadata artefak."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tanggal = tanggal or datetime.now(UTC).strftime("%d-%m-%Y")

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(12, 12, 12)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_title(f"Penawaran {nomor}")
    pdf.set_author(_aman(settings.COMPANY_NAME))
    pdf.set_creator("onprem-ai")
    pdf.add_page()

    _tulis_kepala(pdf, nomor, tanggal)
    _tulis_pelanggan(pdf, data["pelanggan"])
    _tulis_tabel(pdf, data["items"])
    _tulis_total(pdf, data)

    if data["catatan"]:
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Catatan:", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _aman(data["catatan"]))
        pdf.ln(3)

    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(90, 90, 90)
    pdf.multi_cell(
        0,
        4,
        _aman(
            "Dokumen ini dibuat secara lokal oleh onprem-ai. Tidak ada data "
            "yang dikirim ke layanan cloud. Penawaran berlaku setelah "
            "dikonfirmasi oleh kedua pihak."
        ),
    )

    path.write_bytes(bytes(pdf.output()))
    isi = path.read_bytes()
    return {
        "path": str(path),
        "nomor": nomor,
        "sha256": hashlib.sha256(isi).hexdigest(),
        "ukuran": len(isi),
    }
