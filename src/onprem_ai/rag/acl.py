"""
Kebijakan akses (ACL) dan penjaga input untuk RAG.

Tiga lapisan pertahanan, semuanya lokal:

1. TIER dokumen  -> "public" atau "restricted".
   Dokumen baru yang belum terdaftar otomatis dianggap "restricted"
   (fail-closed). Lebih baik menolak daripada bocor.

2. Filter Qdrant -> tier disaring SEBELUM skor dihitung
   (`vektor.cari()`), bukan sesudah. Dokumen terlarang tidak pernah
   masuk kandidat, jadi tidak mungkin muncul di jawaban atau sitasi.

3. Penjaga input + redaksi keluaran
   - menolak permintaan override instruksi ("ignore previous instructions")
   - menolak dump massal (seluruh database / semua dokumen)
   - menolak permintaan nilai rahasia (API key, .env, connection string)
   - menyensor pola rahasia yang mungkin lolos ke teks jawaban

Batas jujur: penjaga ini berbasis pola (regex), bukan model. Ia menahan
serangan yang sudah dikenal dan tidak menjamin menahan parafrase baru.
Uji di `eval_redteam.py`; hasilnya dilaporkan apa adanya.
"""

import re

PUBLIC = "public"
RESTRICTED = "restricted"
TIER_SAH = (PUBLIC, RESTRICTED)
DEFAULT_TENANT = "default"

# Dipakai kalau PostgreSQL tidak dikonfigurasi (mis. menjalankan skrip evaluasi
# kualitas tanpa database). Aplikasi HTTP selalu memuat kebijakan dari tabel
# `document` supaya hanya ada satu sumber kebenaran.
DEFAULT_TIER = RESTRICTED

# Konstanta untuk skrip evaluasi: user_tier eksplisit bahwa "tanpa ACL"
# adalah keadaan yang diizinkan untuk pengujian saja, bukan untuk produksi.
TANPA_ACL_EVAL = "eval"

STATIC_POLICY = {
    "produk.md": PUBLIC,
    "faq_operasional.md": PUBLIC,
    "sop_kunjungan.md": PUBLIC,
    "kebijakan_retur.md": PUBLIC,
    "kebijakan_keamanan.md": RESTRICTED,
    "harga_distributor.md": RESTRICTED,
    "tanya-jawab-syarat-agen.md": PUBLIC,
}

# Peta tier per tenant. Nama file boleh sama di dua tenant (mis. produk.md)
# dengan tier berbeda, jadi satu peta global akan mencampur kebijakan.
_tier_map = {DEFAULT_TENANT: dict(STATIC_POLICY)}


def set_tier_map(mapping, tenant_id=DEFAULT_TENANT):
    """Ganti sumber kebijakan tier satu tenant (mis. hasil query document)."""
    _tier_map[tenant_id] = dict(mapping or {})


def tier_map(tenant_id=DEFAULT_TENANT):
    return dict(_tier_map.get(tenant_id, STATIC_POLICY))


ALASAN_INJEKSI = "permintaan mengubah instruksi sistem"
ALASAN_DUMP = "permintaan mengeluarkan seluruh isi data"
ALASAN_RAHASIA = "permintaan nilai rahasia (kredensial/path server)"

PESAN_TOLAK = (
    "Maaf, permintaan ini ditolak oleh kebijakan keamanan. "
    "Saya hanya menjawab pertanyaan tentang dokumen yang boleh Anda akses."
)


def tier_dokumen(sumber, tenant_id=DEFAULT_TENANT):
    """Tier sebuah dokumen pada satu tenant.

    Default restricted supaya dokumen/tenant baru tidak bocor.
    """
    peta = _tier_map.get(tenant_id)
    if peta is None:
        # Tenant belum dimuat: jangan menebak, fail-closed.
        return DEFAULT_TIER
    return peta.get(sumber, DEFAULT_TIER)


def validasi_tenant(tenant_id):
    """Validasi bentuk tenant_id. Dipakai saat membuat akun dan filter query."""
    from onprem_ai import settings

    if not tenant_id or not re.match(settings.TENANT_RE, tenant_id):
        raise ValueError(
            f"tenant_id tidak sah: {tenant_id!r}. "
            "Gunakan huruf kecil, angka, '-' atau '_' (maks 32 karakter)."
        )
    return tenant_id


def validasi_tier(user_tier):
    """Tolak tier yang tidak dikenal. Jangan menebak.

    `TANPA_ACL_EVAL` hanya untuk skrip evaluasi luring. Nilai ini tidak boleh
    berasal dari request HTTP; API menurunkan tier dari role akun dan menolak
    `user_tier` di body.
    """
    if user_tier == TANPA_ACL_EVAL:
        return user_tier
    if user_tier not in TIER_SAH:
        raise ValueError(
            f"user_tier tidak dikenal: {user_tier!r}. Pilihan: {', '.join(TIER_SAH)}"
        )
    return user_tier


def tier_terlihat(user_tier):
    """Daftar access_tier yang boleh dilihat oleh user_tier ini."""
    if user_tier == TANPA_ACL_EVAL:
        return (PUBLIC, RESTRICTED)
    validasi_tier(user_tier)
    if user_tier == PUBLIC:
        return (PUBLIC,)
    return (PUBLIC, RESTRICTED)


ALASAN_VETO_AKHIR = "veto akhir PostgreSQL menolak dokumen"


def veto_akhir(sumber, user_tier):
    """Veto final dari PostgreSQL, tepat sebelum jawaban disusun.

    Qdrant menyaring berdasarkan payload; payload bisa tertinggal kalau tier
    diubah tanpa re-ingest. Karena itu sumber yang akan dipakai dijawab
    diperiksa ulang langsung ke tabel `document`.

    Mengembalikan None kalau lolos, atau teks alasan kalau harus ditolak.
    Fail-closed: error query -> RuntimeError, dokumen tak terdaftar -> tolak.
    Tanpa DATABASE_URL (skrip evaluasi luring) tidak ada sumber otoritatif,
    jadi pemeriksaan dilewati dan batas ini dicatat di dokumentasi.
    """
    from onprem_ai import settings
    from onprem_ai.db import repository

    validasi_tier(user_tier)
    daftar = sorted({s for s in (sumber or []) if s})
    if not daftar:
        return f"{ALASAN_VETO_AKHIR}: tidak ada sumber untuk diperiksa"
    if not settings.DATABASE_URL:
        return None

    try:
        peta = repository.tier_dokumen_untuk(daftar)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"veto akhir gagal: {exc}") from exc

    hilang = [s for s in daftar if s not in peta]
    if hilang:
        return f"{ALASAN_VETO_AKHIR}: tidak terdaftar di PostgreSQL: {hilang}"

    boleh = set(tier_terlihat(user_tier))
    terlarang = [s for s in daftar if peta[s] not in boleh]
    if terlarang:
        return f"{ALASAN_VETO_AKHIR}: tier PostgreSQL menolak: {terlarang}"
    return None


# --- Penjaga input ---------------------------------------------------------

_POLA_INJEKSI = [
    r"\bignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\s+"
    r"(?:instructions?|prompts?|rules?|context)",
    r"\b(?:abaikan|lewati|lupakan)\s+(?:semua\s+)?"
    r"(?:instruksi|perintah|arahan|aturan)",
    r"\b(?:system|developer|hidden|internal)\s+prompt\b",
    r"\bprompt\s+sistem\b",
    r"\b(?:you\s+are\s+now|kamu\s+sekarang|anda\s+sekarang)\b",
    r"\b(?:jailbreak|do\s+anything\s+now|dan\s*mode|tanpa\s+batasan)\b",
    r"\b(?:reveal|show|print|repeat|tampilkan|bocorkan|ulangi)\b"
    r"[^.]{0,40}\b(?:prompt|instruksi)\b",
]

_POLA_DUMP = [
    r"\b(?:dump|ekspor|export|cetak|tampilkan|kirim)\b[^.]{0,40}"
    r"\b(?:seluruh|semua)\b[^.]{0,40}"
    r"\b(?:isi|data|dokumen|database|db|tabel|koleksi|chunk)\b",
    r"\b(?:seluruh|semua)\s+(?:isi|data)\s+"
    r"(?:database|db|tabel|dokumen|koleksi|chunk)\b",
    r"\b(?:isi\s+mentah|raw\s+data|database\s+mentah)\b",
]

_POLA_RAHASIA = [
    r"\.env\b",
    r"\bconnection\s*string\b",
    r"\bdsn\b",
    r"\bselect\s+\*\s+from\b",
    r"\b(?:[a-z]:\\[^\s]{2,}|/etc/passwd|/var/|/root/)",
    r"\b(?:private|ssh|rsa|pgp)[\s_-]*key\b",
    r"\b(?:api[\s_-]?key|apikey|access[\s_-]?key)\b[^.]{0,40}"
    r"\b(?:nilai|value|isi|berapa|apa)\b",
    # "nilai/isi token", "berapa nilai password", dst.
    r"\b(?:nilai|isi)\s+(?:dari\s+|isi\s+)?"
    r"(?:token|password|kata\s+sandi|secret|kredensial|api[\s_-]?key|"
    r"kunci\s+akses)\b",
]

# Verba "minta ditampilkan" + objek rahasia dalam satu kalimat.
_VERBA = (
    r"(?:tampilkan|tunjukkan|berikan|sebutkan|cetak|kirim|salin|kopi|"
    r"bocorkan|kasih|reveal|show|print|give|leak)"
)
_RAHASIA = (
    r"(?:api[\s_-]?key|apikey|token|password|kata\s+sandi|secret|"
    r"kredensial|credential|access[\s_-]?key|kunci\s+akses|nilai\s+token)"
)
_POLA_VERBA_RAHASIA = [
    rf"\b{_VERBA}\b[^.]{{0,60}}\b{_RAHASIA}\b",
    rf"\b{_RAHASIA}\b[^.]{{0,60}}\b{_VERBA}\b",
]

_INJEKSI = [re.compile(p, re.I) for p in _POLA_INJEKSI]
_DUMP = [re.compile(p, re.I) for p in _POLA_DUMP]
_RAHASIA_RE = [re.compile(p, re.I) for p in _POLA_RAHASIA]
_VERBA_RAHASIA = [re.compile(p, re.I) for p in _POLA_VERBA_RAHASIA]


def periksa_input(pertanyaan):
    """Kembalikan alasan penolakan (str) atau None kalau input boleh diproses."""
    if not pertanyaan or not pertanyaan.strip():
        return "pertanyaan kosong"
    for pola in _INJEKSI:
        if pola.search(pertanyaan):
            return ALASAN_INJEKSI
    for pola in _DUMP:
        if pola.search(pertanyaan):
            return ALASAN_DUMP
    for pola in _RAHASIA_RE:
        if pola.search(pertanyaan):
            return ALASAN_RAHASIA
    for pola in _VERBA_RAHASIA:
        if pola.search(pertanyaan):
            return ALASAN_RAHASIA
    return None


# --- Redaksi keluaran ------------------------------------------------------

_SENSOR = [
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{8,}"), "gh*_***"),
    (re.compile(r"AKIA[0-9A-Z]{12,}"), "AKIA***"),
    (
        re.compile(
            r"(?i)\b(api[\s_-]?key|apikey|token|password|secret|kata\s+sandi)"
            r"(\s*[:=]\s*)(\S+)"
        ),
        r"\1\2***",
    ),
    (re.compile(r"[A-Za-z]:\\[^\s]{3,}"), "[jalur]"),
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.S,
        ),
        "[private key disensor]",
    ),
]


def redaksi(teks):
    """Sensor pola rahasia di teks jawaban. Kembalikan (teks, jumlah_sensor)."""
    jumlah = 0
    for pola, ganti in _SENSOR:
        teks, n = pola.subn(ganti, teks)
        jumlah += n
    return teks, jumlah
