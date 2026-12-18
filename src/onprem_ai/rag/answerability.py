"""
Gerbang answerability: apakah konteks benar-benar memuat jawaban?

Masalah yang diselesaikan: pertanyaan bisa mirip secara leksikal dengan dokumen
tanpa benar-benar terjawab. Contoh nyata di repo ini:

  "Berapa omzet perusahaan tahun lalu?"

SOP memuat kata "omzet" (tanpa angka), sehingga skor hybrid cukup tinggi dan
sistem menjawab dengan kalimat yang tidak menjawab. Reranker tidak menolong
karena urutan chunk sudah benar; yang salah adalah *kelayakan jawab*.

Pendekatan (dua lapis, tanpa model):

1. TIPE JAWABAN -> uang, persen, durasi, tanggal, orang. Konteks harus
   memuat bukti bertipe itu (angka rupiah, persentase, satuan waktu,
   tanggal kalender, nama diri) di segmen yang sama dengan subjeknya.

2. KECOCOKAN ENTITAS -> token penting pertanyaan (nama produk, ukuran,
   kuantitas, kata domain) harus muncul di konteks. Untuk pertanyaan uang,
   produk + kuantitas + harga harus berada di SEGMEN yang sama, sehingga
   harga 4 kg tidak dipinjam untuk menjawab harga 20 kg.

3. FRASA WAJIB -> "harga distributor", "minimal order", "repeat order", dan
   sejenisnya harus muncul utuh. Ini mencegah jawaban dari dokumen yang
   kebetulan memuat salah satu katanya saja.

Batas jujur:
- Berbasis aturan/regex + pencocokan token, bukan model groundedness.
- Parafrase yang tidak berbagi satu kata pun dengan dokumen bisa ditolak.
- Diukur di `scripts/eval_rag_large.py`; hasil apa adanya.
"""

from __future__ import annotations

import math
import re

UANG = "uang"
PERSEN = "persen"
DURASI = "durasi"
TANGGAL = "tanggal"
ORANG = "orang"

_MONEY_NOUN = (
    r"(?:omzet|pendapatan|penghasilan|laba|untung|rugi|harga|biaya|modal|"
    r"gaji|tagihan|anggaran|nilai\s+kontrak|total\s+belanja|ppn)"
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
    r"|\b\d+\s*(?:kali|x)\s*\d+\s*(?:detik|menit|jam|hari|minggu|bulan|tahun)\b"
    r"|\b(?:hari|minggu|bulan|tahun)\s+ke-\d+\b"
    r"|\b(?:satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\s+"
    r"(?:detik|menit|jam|hari|minggu|bulan|tahun)\b",
    re.I,
)
_POLA_DURASI_KUALITATIF = re.compile(r"\b(?:sampai|hingga|selama|sejak)\b", re.I)
_POLA_FREKUENSI = re.compile(
    r"\b(?:setiap|tiap|harian|mingguan|bulanan|tahunan|sebulan|seminggu|"
    r"setahun|sehari)\b",
    re.I,
)
_BULAN = (
    "januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|"
    "november|desember"
)
# Tanggal kalender Indonesia/ISO/numerik. Tahun telanjang ("tahun 2027")
# sengaja tidak dihitung: terlalu mudah muncul tanpa menjawab "sampai kapan".
_POLA_TANGGAL = re.compile(
    rf"\b\d{{1,2}}\s+(?:{_BULAN})\s+\d{{2,4}}\b"
    rf"|\b(?:{_BULAN})\s+\d{{4}}\b"
    r"|\b\d{4}-\d{2}-\d{2}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b",
    re.I,
)
_KATA_WAKTU = {
    "detik",
    "menit",
    "jam",
    "hari",
    "minggu",
    "bulan",
    "tahun",
    "seberapa",
    "kapan",
    "sampai",
    "sejak",
    "tanggal",
}

# Satuan yang bisa muncul di pertanyaan tanpa angka ("per kilogram").
_POLA_SATUAN = re.compile(
    r"\b(kg|kilogram|mm|cm|meter|lembar|pcs|karton|roll|unit|buah|batang)\b",
    re.I,
)

# Nama diri = dua kata berhuruf kapital. JANGAN pakai re.I: sebelumnya pola
# case-insensitive membuat frasa biasa seperti "diri dan" dianggap nama.
_POLA_NAMA = re.compile(r"\b([A-Z][a-z]{2,})\s+([A-Z][a-z]{2,})")
_POLA_GELAR = re.compile(
    r"\b(?:bapak|ibu|pak|bu|sdr|sdri|mr|mrs|ms)\.?\s+[A-Za-z][a-z]+", re.I
)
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
    "harga distributor",
    "masa garansi",
    "daftar harga",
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
    "pelapis",
    "papan",
    "plafon",
    "dinding",
    "air",
    "tali",
    "kayu",
    "script",
    "apps",
    "anti",
    "bocor",
}

# Kata umum yang tidak membedakan jawaban. Sengaja konservatif: kata domain
# (harga, retur, garansi, distributor, ...) TIDAK dimasukkan.
_STOP = {
    "apa",
    "apakah",
    "berapa",
    "bagaimana",
    "kapan",
    "siapa",
    "dimana",
    "mengapa",
    "kenapa",
    "adalah",
    "akan",
    "atau",
    "dengan",
    "dari",
    "dalam",
    "pada",
    "untuk",
    "yang",
    "ini",
    "itu",
    "juga",
    "bisa",
    "dapat",
    "harus",
    "saja",
    "tidak",
    "agar",
    "oleh",
    "secara",
    "cara",
    "jika",
    "bila",
    "mana",
    "proses",
    "perusahaan",
    "sistem",
    "dan",
    "di",
    "ke",
    "the",
    "and",
    "for",
    "with",
    "per",
    "nya",
    "ada",
    "hal",
    "boleh",
    "sama",
    "perlu",
    "wajib",
    "terjadi",
    "dilakukan",
    "memakai",
    "pakai",
    "dipakai",
    "digunakan",
    "berdasarkan",
    "setiap",
    "saat",
    "lolos",
    "biasa",
    "umum",
    "khusus",
    "berbagai",
    "beberapa",
    "target",
    "baru",
    "maksimal",
    "minimal",
    "jumlah",
    "lama",
    "sendiri",
    "tanpa",
    "durasi",
}

_SATUAN = {
    "kg",
    "kilogram",
    "mm",
    "cm",
    "meter",
    "m",
    "lembar",
    "pcs",
    "karton",
    "roll",
    "unit",
    "buah",
    "batang",
}
_SATUAN_NORMAL = {"kilogram": "kg", "meter": "m"}

_PRODUK = {"cat", "pvc", "kawat", "paku", "selang"}

# Kata domain inti yang bobotnya lebih tinggi dan wajib muncul di konteks.
_ENTITAS = {
    "pembelian",
    "pengiriman",
    "administrator",
    "harga",
    "retur",
    "garansi",
    "diskon",
    "kawat",
    "pvc",
    "cat",
    "paku",
    "selang",
}

# Kata kanal/konteks dagang. Bobotnya tinggi saat menghitung kecocokan, tetapi
# tidak wajib muncul: "minimal order kawat bendrat ke distributor" tetap sah
# dijawab dari baris tabel yang hanya memuat produk dan kuantitas. Kanal yang
# mengubah harga ("harga distributor", "harga toko", "harga eceran") tetap
# dijaga oleh _FRASA.
_KATA_KANAL = {"distributor", "toko", "eceran", "vendor", "tempo"}

_ENTITAS_KERAS = _ENTITAS - _PRODUK

_FRASA = (
    "harga distributor",
    "harga toko",
    "harga eceran",
    "minimal order",
    "masa garansi",
    "tempo pembayaran",
    "diskon volume",
    "repeat order",
    "biaya kirim",
    "produk baru",
)

_AMBANG_CAKUPAN = 0.6
# Pertanyaan tanpa tipe jawaban tegas tidak punya bukti terstruktur untuk
# diperiksa, jadi ambangnya lebih longgar. Longgarnya tidak boleh membuat satu
# kata umum yang kebetulan cocok meloloskan pertanyaan di luar cakupan; karena
# itu `periksa` juga mewajibkan minimal dua token pertanyaan yang cocok.
_AMBANG_CAKUPAN_UMUM = 0.4

# Sinonim domain yang sengaja sedikit dan diukur, bukan kamus luas.
_SINONIM = {
    "mengembalikan": ("pulihkan", "tarik"),
    "kembalikan": ("pulihkan", "tarik"),
    "memulihkan": ("pulihkan", "tarik"),
    "survei": ("kunjungan",),
    "izin": ("persetujuan", "setuju"),
    "eceran": ("toko",),
    # Parafrasa percakapan yang muncul pada evaluasi retrieval; pemetaan tetap
    # sempit agar tidak mengubah kata umum menjadi bukti domain yang palsu.
    "mengambil": ("tarik", "pulihkan"),
    "mengambilnya": ("tarik", "pulihkan"),
    "nolak": ("menolak", "ditolak"),
    "nolaknya": ("menolak", "ditolak"),
    "dicek": ("tinjau", "periksa", "ditinjau"),
    "sinyal": ("koneksi", "internet"),
    "hilang": ("terputus",),
    "dicoba": ("uji", "menguji"),
    "dipulihkan": ("restore", "pulihkan", "uji"),
    "backup": ("cadangan",),
    "bikin": ("buat", "membuat", "menyusun"),
    "tugas": ("aksi", "tindak lanjut"),
    "orang": ("manusia",),
    "pesan": ("order", "pemesanan"),
    "kilo": ("kg", "kilogram"),
    "belanja": ("pembelian",),
    "potongan": ("diskon",),
    "telat": ("terlambat",),
    "bayar": ("tagihan", "pembayaran"),
}


# --- Token & pencocokan ----------------------------------------------------


def _token(teks: str) -> list[str]:
    return [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9]+", teks or "")
        if w.lower() not in _STOP
    ]


def _varian(kata: str) -> set[str]:
    """Varian morfologis ringan bahasa Indonesia (tanpa stemmer penuh)."""
    w = kata.lower()
    hasil = {w}
    if len(w) > 5 and w.endswith("nya"):
        hasil.add(w[:-3])
    for suf in ("kan", "an", "i"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            dasar = w[: -len(suf)]
            hasil.add(dasar)
            if suf == "an" and dasar.endswith("y"):
                hasil.add(dasar[:-1] + "i")
    dasar_awal = set(hasil)
    for v in dasar_awal:
        if v.startswith("meny") and len(v) > 6:
            hasil.add("s" + v[4:])
        if v.startswith("menin") and len(v) > 6:
            hasil.add("tin" + v[5:])
        for pre in (
            "meng",
            "meny",
            "mem",
            "men",
            "me",
            "di",
            "ter",
            "ber",
            "peng",
            "pen",
            "per",
            "pe",
            "ke",
        ):
            if v.startswith(pre) and len(v) > len(pre) + 2:
                sisa = v[len(pre) :]
                hasil.add(sisa)
                # Pemulihan nasal bahasa Indonesia: "memulihkan" -> "pulihkan",
                # "menulis" -> "tulis", "mengerjakan" -> "kerjakan". Tanpa ini,
                # "dipulihkan" di dokumen tidak pernah cocok dengan "memulihkan"
                # yang ditanyakan user.
                if sisa[:1] in "aiueo":
                    if pre == "mem":
                        hasil.add("p" + sisa)
                    elif pre == "men":
                        hasil.add("t" + sisa)
                    elif pre == "meng":
                        hasil.add("k" + sisa)
                if pre == "peng":
                    hasil.add("k" + sisa)
                break
    # Buang varian yang terlalu pendek agar tidak mencocokkan sembarang kata.
    return {v for v in hasil if len(v) >= 3}


def _cocok(a: str, b: str) -> bool:
    if a == b:
        return True
    for x in _varian(a):
        for y in _varian(b):
            if x == y:
                return True
            if min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)):
                return True
    return False


def _cocok_teks(kata: str, teks_kata: set[str]) -> bool:
    if any(_cocok(kata, t) for t in teks_kata):
        return True
    for sinonim in _SINONIM.get(kata, ()):
        if any(_cocok(sinonim, t) for t in teks_kata):
            return True
    return False


def _cakupan(pertanyaan: str, teks: str) -> float:
    """Fraksi berbobot token pertanyaan yang muncul di teks."""
    tokens = _token(pertanyaan)
    if not tokens:
        return 1.0
    teks_kata = set(_token(teks))
    total = 0.0
    cocok = 0.0
    for t in tokens:
        bobot = (
            2.0
            if (t in _ENTITAS or t in _KATA_KANAL or t in _SATUAN or t.isdigit())
            else 1.0
        )
        total += bobot
        if _cocok_teks(t, teks_kata):
            cocok += bobot
    return cocok / total if total else 1.0


def _frasa_diminta(pertanyaan: str) -> list[str]:
    q = " ".join((pertanyaan or "").lower().split())
    return [f for f in _FRASA if f in q]


def _frasa_ada(pertanyaan: str, teks: str) -> bool:
    """Semua frasa wajib harus muncul (tokennya) di teks."""
    if not teks:
        return False
    teks_kata = set(_token(teks))
    for frasa in _frasa_diminta(pertanyaan):
        for kata in frasa.split():
            if kata in _STOP:
                continue
            if not _cocok_teks(kata, teks_kata):
                return False
    return True


def _kuantitas(teks: str) -> set[tuple[str, str]]:
    hasil = set()
    for n, satuan in re.findall(
        r"\b(\d+)\s*(kg|kilogram|mm|cm|meter|lembar|pcs|karton|roll|unit|buah|batang)\b",
        (teks or "").lower(),
    ):
        hasil.add((n, _SATUAN_NORMAL.get(satuan, satuan)))
    return hasil


def _satuan(teks: str) -> set[str]:
    return {
        _SATUAN_NORMAL.get(s.lower(), s.lower())
        for s in _POLA_SATUAN.findall(teks or "")
    }


def _segmen(teks: str) -> list[str]:
    """Pecah teks menjadi baris tabel utuh dan kalimat biasa.

    Tabel disimpan sebagai satu unit saat ingest, sehingga beberapa baris
    tabel bisa tergabung dalam satu baris teks dengan pemisah "| |". Baris
    tetap dipisahkan di sini agar harga satu produk tidak dipinjam untuk
    produk lain.
    """
    hasil = []
    for baris in (teks or "").splitlines():
        baris = baris.strip()
        if not baris:
            continue
        if baris.startswith("|"):
            potongan = [baris]
        else:
            potongan = re.split(r"(?<=[.!?])\s+", baris)
        for bagian in potongan:
            bagian = bagian.strip()
            if not bagian:
                continue
            if bagian.startswith("|"):
                hasil.extend(
                    s.strip() for s in re.split(r"\|\s+\|", bagian) if s.strip()
                )
            else:
                hasil.append(bagian)
    return hasil


# --- Tipe jawaban ----------------------------------------------------------


def jenis_jawaban(pertanyaan: str) -> str | None:
    """Tipe jawaban yang diminta, atau None bila tidak ditegakkan."""
    q = " ".join((pertanyaan or "").lower().split())
    if not q:
        return None
    if re.search(
        r"\bberapa\b.*\b(?:persen|persentase|ppn)\b|\b(?:persentase|ppn)\b", q
    ):
        return PERSEN
    # TANGGAL ketat hanya untuk pertanyaan keabsahan/tanggal efektif.
    # "Sampai kapan data bertahan?" adalah pertanyaan durasi dan sah dijawab
    # batas kualitatif ("sampai cache dibersihkan"), bukan tanggal kalender.
    if re.search(
        r"\bkapan\b.*\b(?:berlaku|berakhir|efektif|dimulai|ditetapkan|"
        r"dibuat|diterbitkan|selesai|jatuh\s+tempo)\b"
        r"|\btanggal\s+berapa\b|\bsejak\s+kapan\b|\bberapa\s+tanggal\b",
        q,
    ):
        return TANGGAL
    if re.search(r"\bseberapa\s+sering\b", q):
        return DURASI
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


# --- Bukti per tipe --------------------------------------------------------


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


def _uang_untuk(pertanyaan: str, teks: str, judul: str = "") -> bool:
    """Bukti uang harus satu segmen dengan produk + kuantitas yang ditanya."""
    q_produk = {p for p in _PRODUK if re.search(rf"\b{p}\b", pertanyaan.lower())}
    q_kuantitas = _kuantitas(pertanyaan)
    q_satuan = _satuan(pertanyaan)

    for seg in _segmen(teks):
        if not _POLA_UANG.search(seg):
            continue
        if q_kuantitas and not q_kuantitas <= _kuantitas(seg):
            continue
        # Satuan tanpa angka ("per kilogram") juga harus cocok dengan baris
        # tabel. Tanpa ini, harga per karton dipinjam untuk harga per kg.
        if q_satuan and not q_satuan <= _satuan(seg):
            continue
        if q_produk:
            seg_produk = {p for p in _PRODUK if re.search(rf"\b{p}\b", seg.lower())}
            # Produk lain di segmen yang sama = salah produk, bukan ambigu.
            # Bila segmen tidak menyebut produk apa pun, kuantitas + cakupan
            # yang menentukan (konteks tetap tidak boleh dibantah).
            if seg_produk and not (q_produk & seg_produk):
                continue
        if _cakupan(pertanyaan, f"{judul} {seg}") >= _AMBANG_CAKUPAN:
            return True
    return False


def _subjek_pertanyaan(pertanyaan: str) -> list[str]:
    """Token isi pertanyaan di luar kata tanya/waktu: subjek yang ditanya.

    "Berapa lama klaim garansi diproses?" -> [klaim, garansi, diproses].
    Dipakai menuntut bukti bertipe berada di segmen yang menyebut subjek
    yang sama, bukan durasi/tanggal milik hal lain di chunk yang sama.
    """
    return [t for t in _token(pertanyaan) if t not in _KATA_WAKTU and not t.isdigit()]


def _bukti_dengan_subjek(pertanyaan, teks, judul, pola_list) -> bool:
    """Ada segmen berpola bukti yang juga menyebut subjek pertanyaan.

    Judul ikut dihitung sebagai konteks segmen: pada baris tabel, subjek
    sering hanya ada di heading ("Masa Garansi: | Produk | 14 hari |").
    Tanpa subjek yang bisa diekstrak, perilaku lama dipertahankan (pola
    di segmen mana pun cukup).
    """
    subjek = _subjek_pertanyaan(pertanyaan)
    for seg in _segmen(teks):
        if not any(p.search(seg) for p in pola_list):
            continue
        if not subjek:
            return True
        kata_seg = set(_token(f"{judul} {seg}"))
        if any(_cocok_teks(s, kata_seg) for s in subjek):
            return True
    return False


def _durasi_untuk(pertanyaan: str, teks: str, judul: str = "") -> bool:
    return _bukti_dengan_subjek(
        pertanyaan,
        teks,
        judul,
        [_POLA_DURASI, _POLA_DURASI_KUALITATIF, _POLA_FREKUENSI],
    )


def _tanggal_untuk(pertanyaan: str, teks: str, judul: str = "") -> bool:
    return _bukti_dengan_subjek(pertanyaan, teks, judul, [_POLA_TANGGAL])


def jarak_bukti_terdekat(pertanyaan: str, teks: str) -> int:
    """Jarak token terdekat antara bukti bertipe dan subjek di segmen sama.

    "Klaim garansi diproses maksimal 14 hari kerja" berjarak kecil;
    "Setelah lewat 7 hari, barang ... diproses sebagai klaim garansi"
    berjarak lebih besar. Dipakai memilih di antara kandidat yang sama-sama
    lolos gerbang untuk pertanyaan bertipe. Inf bila tidak ada bukti.
    """
    pola_list = [_POLA_DURASI, _POLA_TANGGAL, _POLA_PERSEN]
    subjek = _subjek_pertanyaan(pertanyaan)
    terbaik = math.inf
    for seg in _segmen(teks):
        seg_rendah = seg.lower()
        token = [
            (m.group(0), m.start(), m.end())
            for m in re.finditer(r"[A-Za-z0-9]+", seg_rendah)
        ]
        if not token:
            continue
        indeks_bukti = set()
        for pola in pola_list:
            for cocok in pola.finditer(seg):
                for i, (_, awal, akhir) in enumerate(token):
                    if awal < cocok.end() and akhir > cocok.start():
                        indeks_bukti.add(i)
        if not indeks_bukti:
            continue
        indeks_subjek = {
            i
            for i, (kata, _, _) in enumerate(token)
            if any(_cocok(s, kata) for s in subjek)
        }
        for i in indeks_bukti:
            for j in indeks_subjek:
                terbaik = min(terbaik, abs(i - j))
    return int(terbaik) if terbaik != math.inf else 10**9


def periksa(pertanyaan: str, konteks: list[str], judul: str = "") -> str | None:
    """Alasan penolakan bila konteks tidak mendukung, atau None kalau layak."""
    tipe = jenis_jawaban(pertanyaan)
    teks = "\n".join(k or "" for k in konteks)
    if not teks.strip():
        return "konteks kosong"
    if not _frasa_ada(pertanyaan, f"{judul} {teks}"):
        return "frasa kunci pertanyaan tidak ada di konteks"

    # Kata domain yang menentukan makna pertanyaan harus ada. Contoh: "retur
    # maksimal untuk pembelian biasa" tidak boleh dijawab dari aturan uji
    # produk baru, karena kata "pembelian" tidak ada di sana.
    teks_kata = set(_token(f"{judul} {teks}"))
    tokens_q = _token(pertanyaan)
    wajib = _ENTITAS_KERAS if tipe == UANG else _ENTITAS
    hilang = [t for t in tokens_q if t in wajib and not _cocok_teks(t, teks_kata)]
    if hilang:
        return "kata kunci domain tidak ada di konteks: " + ", ".join(hilang)

    # Kanal dagang ("distributor", "toko", ...) hanya wajib bila pertanyaan
    # tidak punya entitas domain lain yang sudah terbukti ada di konteks.
    # "Minimal order kawat bendrat ke distributor" tetap sah dijawab dari baris
    # tabel yang menyebut produk dan kuantitas. Sebaliknya "repeat order
    # minimal untuk distributor" tetap ditolak bila konteksnya hanya aturan
    # repeat order produk baru tanpa menyebut distributor.
    kanal_hilang = [
        t for t in tokens_q if t in _KATA_KANAL and not _cocok_teks(t, teks_kata)
    ]
    if kanal_hilang:
        entitas_lain = [
            t
            for t in tokens_q
            if t not in _KATA_KANAL
            and (t in _ENTITAS or any(s in _ENTITAS for s in _SINONIM.get(t, ())))
        ]
        if not any(_cocok_teks(t, teks_kata) for t in entitas_lain):
            return "kata kunci domain tidak ada di konteks: " + ", ".join(kanal_hilang)

    if tipe == UANG:
        if _uang_untuk(pertanyaan, teks, judul):
            return None
        return "konteks tidak memuat angka uang yang cocok dengan produk/kuantitas"

    if tipe == ORANG:
        # Nama yang valid adalah bukti langsung; cakupan token tidak diminta
        # karena pertanyaan identitas sering hanya menyebut peran ("pemilik
        # saham") yang tidak muncul di kalimat jawaban.
        if _ada_orang(teks):
            return None
        return "konteks tidak memuat nama orang"

    cakupan = _cakupan(pertanyaan, f"{judul} {teks}")
    ambang = _AMBANG_CAKUPAN if tipe else _AMBANG_CAKUPAN_UMUM
    if cakupan < ambang:
        return f"kecocokan entitas rendah ({cakupan:.2f} < {ambang})"
    if tipe is None:
        cocok = [t for t in tokens_q if _cocok_teks(t, teks_kata)]
        if len(tokens_q) >= 2 and len(cocok) < 2:
            return "kecocokan entitas rendah (hanya satu kata umum cocok)"
        if len(cocok) >= 2:
            # Bukti tidak boleh hanya tersebar: dua token yang cocok harus
            # muncul bersama dalam satu segmen (heading chunk dihitung
            # sebagai konteks segmennya, karena heading adalah ruang
            # lingkup bagian — mis. langkah "sampel fisik bila ada produk
            # baru" di bawah heading "Persiapan sebelum kunjungan").
            # Tanpa aturan ini, "jumlah toko aktif" lolos dari chunk yang
            # memuat "toko" dan "aktif" di kalimat yang sama sekali berbeda.
            kata_judul = set(_token(judul))
            if not any(
                sum(1 for t in cocok if _cocok_teks(t, kata_judul | set(_token(seg))))
                >= 2
                for seg in _segmen(teks)
            ):
                return (
                    "bukti pertanyaan tersebar antar kalimat tanpa "
                    "segmen yang memuatnya bersama"
                )

    if tipe == PERSEN:
        segmen = [s for s in _segmen(teks) if _POLA_PERSEN.search(s)]
        if not segmen:
            return "konteks tidak memuat angka persentase"
        return None
    if tipe == DURASI:
        if not _durasi_untuk(pertanyaan, teks, judul):
            return (
                "konteks tidak memuat bukti durasi untuk subjek yang ditanya "
                "(angka atau batas waktu pada subjek yang sama)"
            )
        return None
    if tipe == TANGGAL:
        if not _tanggal_untuk(pertanyaan, teks, judul):
            return "konteks tidak memuat tanggal untuk subjek yang ditanya"
        return None
    return None


_POLA_ANGKA_JAWABAN = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|persen)?", re.I)


def _normalisasi_angka(teks: str) -> str:
    """Samakan format angka yang setara untuk perbandingan substring."""
    hasil = (teks or "").lower()
    hasil = re.sub(r"\s+(%|persen\b)", r"\1", hasil)
    hasil = hasil.replace(".", "").replace(",", ".")
    return re.sub(r"\s+", " ", hasil)


def verifikasi_sitasi(jawaban: str, konteks: list[dict]) -> str | None:
    """Pastikan angka material pada jawaban ekstraktif ada pada chunk tersitasi.

    Verifier ini sengaja sempit: hanya angka yang dapat diverifikasi secara
    deterministik. Jawaban tanpa angka (prosedur/definisi) lolos, sedangkan
    angka yang tidak ditemukan pada heading/teks chunk tersitasi ditolak.
    """
    if not konteks:
        return "tidak ada konteks tersitasi untuk diverifikasi"
    bukti = _normalisasi_angka(
        " ".join(
            f"{chunk.get('heading') or ''} {chunk.get('text') or ''}"
            for chunk in konteks
        )
    )
    hilang = []
    for angka in _POLA_ANGKA_JAWABAN.findall(jawaban or ""):
        token = angka.strip()
        if token and _normalisasi_angka(token) not in bukti:
            hilang.append(token)
    if hilang:
        return "angka jawaban tidak ditemukan pada chunk tersitasi: " + ", ".join(
            dict.fromkeys(hilang)
        )
    return None
