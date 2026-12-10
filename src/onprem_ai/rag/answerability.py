"""
Gerbang answerability: apakah konteks benar-benar memuat jawaban?

Masalah yang diselesaikan: pertanyaan bisa mirip secara leksikal dengan dokumen
tanpa benar-benar terjawab. Contoh nyata di repo ini:

  "Berapa omzet perusahaan tahun lalu?"

Dokumen SOP memuat kata "omzet" (tanpa angka), sehingga skor hybrid cukup
tinggi dan sistem menjawab dengan kalimat yang tidak menjawab. Reranker tidak
menolang karena urutan chunk sudah benar; yang salah adalah *kelayakan jawab*.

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
    r"|\d[\d.,]*\s*(?:rupiah|juta|miliar|milyar|ribu|rb)\b"
    # Angka dengan pemisah ribuan gaya Indonesia ("138.000"). Tanpa awalan
    # "Rp" pun ini bukti kuat untuk pertanyaan uang.
    r"|\b\d{1,3}(?:\.\d{3})+(?:,\d+)?\b",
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
_POLA_DURASI_KUALITATIF = re.compile(r"\b(?:sampai|hingga|selama|sejak)\b", re.I)
# Gelar boleh huruf kecil ("pak budi"); nama diri setelah gelar tidak ikut
# diabaikan karena pola ini memang menandai adanya orang.
_POLA_GELAR = re.compile(
    r"\b(?:bapak|ibu|pak|bu|sdr|sdri|mr|mrs|ms)\.?\s+[A-Za-z][a-z]+", re.I
)
# Nama diri = dua kata berhuruf kapital. JANGAN pakai re.I: sebelumnya pola
# case-insensitive membuat frasa biasa seperti "diri dan" dianggap nama,
# sehingga pertanyaan ORANG hampir selalu lolos.
_POLA_NAMA = re.compile(r"\b([A-Z][a-z]{2,})\s+([A-Z][a-z]{2,})")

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
    "faseempat",
    "fase lima",
    "fase enam",
}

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


def _subjek_durasi(pertanyaan: str) -> str | None:
    """Kata benda yang ditanyakan setelah 'berapa lama'.

    'Berapa lama data lokal ...'   -> 'data'
    'Berapa lama garansi produk?'  -> 'garansi'
    'Berapa lama prosesnya?'       -> 'proses'
    """
    q = " ".join((pertanyaan or "").lower().split())
    cocok = re.search(r"\bberapa\s+lama\s+([a-z][a-z0-9_-]*)", q)
    if not cocok:
        return None
    kata = cocok.group(1)
    if kata.endswith("nya") and len(kata) > 4:
        kata = kata[:-3]
    return kata or None


def _sebut_subjek(kalimat: str, subjek: str) -> bool:
    return re.search(rf"\b{re.escape(subjek)}", kalimat, re.I) is not None


def _ada_durasi(teks: str, pertanyaan: str | None = None) -> bool:
    """Cek apakah konteks memuat bukti durasi untuk pertanyaan.

    Bukti diterima hanya bila kalimat yang sama memuat SUBJEK pertanyaan
    beserta salah satu dari:

    - durasi berangka ('90 hari'), atau
    - penanda batas waktu kualitatif ('sampai', 'hingga', 'selama', 'sejak').

    Ini menutup dua kesalahan lama: angka durasi milik hal lain (mis. masa
    uji produk) tidak lagi menjawab pertanyaan garansi, dan jawaban kualitatif
    yang benar ("bertahan sampai cache dibersihkan") tidak lagi ditolak hanya
    karena tidak ada angka.

    Batas jujur: bila subjek pertanyaan tidak bisa diekstrak (mis. "berapa
    lama prosesnya?" -> subjek "proses" tetap diekstrak; tetapi pertanyaan
    yang sama sekali tanpa kata benda), bukti durasi berangka di konteks mana
    pun masih diterima. Lihat README "Batasan terbuka".
    """
    subjek = _subjek_durasi(pertanyaan) if pertanyaan else None
    kalimat = re.split(r"(?<=[.!?])\s+|\n+", teks or "")

    if subjek:
        for k in kalimat:
            if _sebut_subjek(k, subjek) and (
                _POLA_DURASI.search(k) or _POLA_DURASI_KUALITATIF.search(k)
            ):
                return True
        return False

    # Tanpa subjek yang bisa diekstrak: hanya durasi berangka yang dianggap
    # bukti. Penanda kualitatif sendirian terlalu lemah (dulu ini meloloskan
    # "Fase 3 sampai 5").
    return bool(_POLA_DURASI.search(teks or ""))


_CEK = {
    UANG: _ada_uang,
    PERSEN: _ada_persen,
    DURASI: _ada_durasi,
    ORANG: _ada_orang,
}

_PESAN = {
    UANG: "konteks tidak memuat angka uang (rupiah/juta/miliar)",
    PERSEN: "konteks tidak memuat angka persentase",
    DURASI: "konteks tidak memuat bukti durasi (angka atau batas waktu)",
    ORANG: "konteks tidak memuat nama orang",
}


def periksa(pertanyaan: str, konteks: list[str]) -> str | None:
    """Alasan penolakan bila konteks tidak mendukung tipe jawaban, atau None."""
    tipe = jenis_jawaban(pertanyaan)
    if tipe is None:
        return None
    teks = "\n".join(k or "" for k in konteks)
    if tipe == DURASI:
        if not _ada_durasi(teks, pertanyaan):
            return _PESAN[DURASI]
        return None
    if _CEK[tipe](teks):
        return None
    return _PESAN[tipe]
