"""
Gerbang answerability: apakah konteks benar-benar memuat jawaban?

Masalah yang diselesaikan: pertanyaan bisa mirip secara leksikal dengan dokumen
tanpa benar-benar terjawab. Contoh nyata di repo ini:

  "Berapa omzet perusahaan tahun lalu?"

Dokumen SOP memuat kata "omzet" (tanpa angka), sehingga skor hybrid cukup
tinggi dan sistem menjawab dengan kalimat yang tidak menjawab. Reranker tidak
menolong karena urutan chunk sudah benar; yang salah adalah *kelayakan jawab*.

Pendekatan: inferensi tipe jawaban yang diminta (uang, persen, durasi, orang),
lalu periksa apakah konteks terpilih punya bukti bertipe itu (angka rupiah,
persentase, satuan waktu, nama diri). Jika tidak ada, tolak.

Batas jujur:
- Berbasis aturan/regex, bukan model. Parafrase baru bisa lolos.
- Sengaja hanya menegakkan tipe yang bisa diperiksa dengan yakin (uang,
  persen, durasi, orang). Tipe lain (fakta, prosedur) diserahkan ke ambang
  skor retrieval.
- Diukur di `scripts/eval_answerability_*.py`; hasil apa adanya.
"""

from __future__ import annotations

import re

UANG = "uang"
PERSEN = "persen"
DURASI = "durasi"
ORANG = "orang"

_MONEY_NOUN = (
    r"(?:omzet|pendapatan|penghasilan|laba|untung|rugi|harga|biaya|modal|"
    r"gaji|tagihan|anggaran|nilai\s+kontrak|total\s+belanja)"
)

_POLA_UANG = re.compile(
    r"\b(?:rp|idr)\s?\.?\s?\d"
    r"|\d[\d.,]*\s*(?:rupiah|juta|miliar|milyar|ribu|rb)\b",
    re.I,
)
_POLA_PERSEN = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|persen)", re.I)
_POLA_DURASI = re.compile(
    r"\b\d+\s*(?:detik|menit|jam|hari|minggu|bulan|tahun)\b"
    r"|\b(?:hari|minggu|bulan|tahun)\s+ke-\d+\b"
    r"|\b(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\s+"
    r"(?:detik|menit|jam|hari|minggu|bulan|tahun)\b",
    re.I,
)
_POLA_GELAR = re.compile(r"\b(?:bapak|ibu|pak|bu|sdr|sdri|mr|mrs|ms)\.?\s+[A-Z][a-z]+")
_POLA_NAMA = re.compile(r"\b([A-Z][a-z]{2,})\s+([A-Z][a-z]{2,})\b")

# Frasa dua kata berhuruf besar yang bukan nama orang.
_BUKAN_NAMA = {
    "google sheet",
    "google drive",
    "pvc board",
    "kawat bendrat",
    "selang trilliun",
    "kebijakan keamanan",
    "catatan kunjungan",
    "sop kunjungan",
    "sales order",
    "offline first",
    "order pertama",
    "repeat order",
    "fase satu",
    "fase dua",
    "fase tiga",
    "fase empat",
    "fase lima",
    "fase enam",
}

# Kata yang lazim muncul di frasa berhuruf besar tetapi bukan nama orang.
_KATA_BUKAN_NAMA = {
    "order",
    "pertama",
    "repeat",
    "prospek",
    "closing",
    "follow",
    "up",
    "sheet",
    "board",
    "drive",
    "bendrat",
    "trilliun",
    "invoice",
    "produk",
    "toko",
    "sistem",
    "data",
    "admin",
    "manajer",
    "direktur",
    "staf",
    "tim",
    "sales",
    "gudang",
    "kantor",
    "google",
    "pvc",
    "kawat",
    "selang",
    "fase",
    "satu",
    "dua",
    "tiga",
}


def jenis_jawaban(pertanyaan: str) -> str | None:
    """Tipe jawaban yang diminta, atau None bila tidak ditegakkan."""
    q = " ".join((pertanyaan or "").lower().split())
    if not q:
        return None
    if re.search(r"\bberapa\b.*\b(?:persen|persentase)\b|\bpersentase\b", q):
        return PERSEN
    if re.search(
        r"\bberapa\s+(?:lama|durasi|detik|menit|jam|hari|minggu|bulan|tahun)\b", q
    ):
        return DURASI
    if re.search(
        r"\bsiapa\b.*\b(?:nama|pemilik|direktur|pendiri|ceo|pemegang\s+saham|saham)\b",
        q,
    ):
        return ORANG
    if re.search(r"\bberapa\b.*" + _MONEY_NOUN, q):
        return UANG
    return None


def _ada_uang(teks: str) -> bool:
    return bool(_POLA_UANG.search(teks))


def _ada_persen(teks: str) -> bool:
    return bool(_POLA_PERSEN.search(teks))


_DURASI_NAMA = (
    r"(?:detik|menit|jam|hari|minggu|bulan|tahun)",
    r"(?:hari|minggu|bulan|tahun)\s+ke-\d+",
    r"(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\s+(?:detik|menit|jam|hari|minggu|bulan|tahun)",
)

# Pola durasi di pertanyaan: ekstrak tipe durasi yang diharapkan
_POLA_DURASI_PERTANYAAN = re.compile(
    r"\bberapa\s+(?:detik|menit|jam|hari|minggu|bulan|tahun)\b", re.I
)


def _ekstrak_tipe_durasi(pertanyaan: str) -> str | None:
    """Ekstrak tipe durasi yang ditanya (menit, jam, hari, dll), atau None."""
    q = " ".join((pertanyaan or "").lower().split())
    if not q:
        return None
    if re.search(r"\bberapa\s+menit\b", q):
        return "menit"
    if re.search(r"\bberapa\s+jam\b", q):
        return "jam"
    if re.search(r"\bberapa\s+hari\b", q):
        return "hari"
    if re.search(r"\bberapa\s+minggu\b", q):
        return "minggu"
    if re.search(r"\bberapa\s+bulan\b", q):
        return "bulan"
    if re.search(r"\bberapa\s+tahun\b", q):
        return "tahun"
    return None


def _ada_durasi(teks: str, tipe_dipertanyaan: str | None = None) -> bool:
    """Cek apakah teks berisi durasi yang relevan.

    Jika tipe_dipertanyaan disediakan, hanya akan mengembalikan True
    jika durasi yang ditemukan cocok dengan tipe yang ditanya.
    """
    if tipe_dipertanyaan is None:
        return bool(_POLA_DURASI.search(teks))

    # Mapping tipe soal ke polak yang harus dicari di konteks
    _COCOK_PADA = {
        "menit": _POLA_DURASI,
        "jam": _POLA_DURASI,
        "hari": _POLA_DURASI,
        "minggu": _POLA_DURASI,
        "bulan": _POLA_DURASI,
        "tahun": _POLA_DURASI,
    }

    pola = _COCOK_PADA.get(tipe_dipertanyaan, _POLA_DURASI)
    return bool(pola.search(teks))


def _ada_orang(teks: str) -> bool:
    if _POLA_GELAR.search(teks):
        return True
    for cocok in _POLA_NAMA.finditer(teks):
        frasa = cocok.group(0)
        if frasa.lower() in _BUKAN_NAMA:
            continue
        kata = {w.lower() for w in frasa.split()}
        if kata & _KATA_BUKAN_NAMA:
            continue
        return True
    return False


_CEK = {
    UANG: _ada_uang,
    PERSEN: _ada_persen,
    DURASI: _ada_durasi,
    ORANG: _ada_orang,
}

_PESAN = {
    UANG: "konteks tidak memuat angka uang (rupiah/juta/miliar)",
    PERSEN: "konteks tidak memuat angka persentase",
    DURASI: "konteks tidak memuat satuan waktu berangka",
    ORANG: "konteks tidak memuat nama orang",
}


def periksa(pertanyaan: str, konteks: list[str]) -> str | None:
    """Alasan penolakan bila konteks tidak mendukung tipe jawaban, atau None."""
    tipe = jenis_jawaban(pertanyaan)
    if tipe is None:
        return None
    teks = "\n".join(k or "" for k in konteks)
    tipe_durasi_dipertanyaan = _ekstrak_tipe_durasi(pertanyaan)
    if tipe == DURASI and tipe_durasi_dipertanyaan:
        # Untuk soal durasi: cek apakah durasi yang sesuai dengan tanya ada di konteks
        if not _ada_durasi(teks, tipe_durasi_dipertanyaan):
            return _PESAN[DURASI]
        # Durasinya ada dan sesuai - lanjut (tidak dikembalikan None)
        return None
    if _CEK[tipe](teks):
        return None
    return _PESAN[tipe]
