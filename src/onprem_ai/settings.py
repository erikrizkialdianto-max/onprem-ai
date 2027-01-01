"""
Konfigurasi aplikasi dari environment.

Satu sumber untuk semua path dan koneksi. Tidak ada path relatif terhadap CWD,
jadi aplikasi bisa dijalankan dari mana saja.
"""

import json as _json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _muat_env(path=None):
    """Baca .env sederhana (KEY=VALUE) tanpa dependensi tambahan."""
    path = Path(path or ROOT / ".env")
    if not path.exists():
        return
    for baris in path.read_text(encoding="utf-8").splitlines():
        baris = baris.strip()
        if not baris or baris.startswith("#") or "=" not in baris:
            continue
        kunci, nilai = baris.split("=", 1)
        kunci = kunci.strip()
        nilai = nilai.strip().strip('"').strip("'")
        os.environ.setdefault(kunci, nilai)


_muat_env()


def _path(env, default):
    return Path(os.environ.get(env) or default).expanduser().resolve()


# --- Multi-tenant ----------------------------------------------------------
# Tenant diturunkan dari akun user saat login. Nilai default menjaga satu
# instalasi lama tetap berjalan tanpa migrasi data. Format dibatasi supaya
# tenant tidak bisa dipakai untuk menyuntikkan nama koleksi/path.
DEFAULT_TENANT = "default"
TENANT_RE = r"^[a-z0-9][a-z0-9_-]{0,31}$"

# --- Direktori -------------------------------------------------------------

DATA_DIR = _path("DATA_DIR", ROOT / "data")
DOCS_DIR = _path("DOCS_DIR", DATA_DIR / "docs")
DATASET_DIR = _path("DATASET_DIR", DATA_DIR / "datasets")
STORAGE_DIR = _path("STORAGE_DIR", ROOT / "storage")

INDEX_PATH = STORAGE_DIR / "index.joblib"
QDRANT_DIR = STORAGE_DIR / "qdrant"
MODEL_NLP_PATH = STORAGE_DIR / "models" / "model_nlp.joblib"
MODEL_RERANK_PATH = STORAGE_DIR / "reranker.joblib"
AUDIT_FALLBACK = STORAGE_DIR / "audit.jsonl"
OUTBOUND_DIR = _path("OUTBOUND_DIR", STORAGE_DIR / "outbound")
PERTANYAAN_LATIH = DATA_DIR / "pertanyaan_latih.json"
COMPLIANCE_RULES_PATH = _path(
    "COMPLIANCE_RULES_PATH", DATA_DIR / "compliance" / "rules.json"
)

# --- Koneksi & model -------------------------------------------------------

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "",
).strip()

QDRANT_URL = os.environ.get("QDRANT_URL", "").strip()
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "").strip() or None
QDRANT_COLLECTION = os.environ.get("QDRANT_COLLECTION", "sop_docs")

MODEL_EMBEDDING = os.environ.get(
    "MODEL_EMBEDDING", "minishlab/potion-multilingual-128M"
)

# --- HTTP & sesi -----------------------------------------------------------

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8788"))
SESSION_TTL_HOURS = int(os.environ.get("SESSION_TTL_HOURS", "8"))
MIN_PASSWORD_LENGTH = int(os.environ.get("MIN_PASSWORD_LENGTH", "10"))
AUDIT_RETENTION_DAYS = int(os.environ.get("AUDIT_RETENTION_DAYS", "365"))

# Sinonim khusus RETRIEVAL (perluasan istilah kueri), bukan gerbang jawaban.
# Default sempit dan terukur; override lewat env RETRIEVAL_SINONIM_JSON,
# contoh: {"syarat": ["kesiapan", "pertimbangan"]}
try:
    SINONIM_RETRIEVAL = _json.loads(
        os.environ.get("RETRIEVAL_SINONIM_JSON", "") or "{}"
    )
    if not isinstance(SINONIM_RETRIEVAL, dict):
        SINONIM_RETRIEVAL = {}
except _json.JSONDecodeError:
    SINONIM_RETRIEVAL = {}
if not SINONIM_RETRIEVAL:
    SINONIM_RETRIEVAL = {
        "syarat": ["kesiapan", "pertimbangan", "kualifikasi"],
        "daftar": ["registrasi", "pendaftaran"],
    }

# Istilah yang membuat jalan pintas kurasi boleh menyala: pertanyaan harus
# menyebut salah satunya (agen/mitra). Override lewat env KURASI_TERMS_JSON
# berupa daftar JSON, contoh: ["agen", "mitra", "keagenan"]
try:
    KATA_KURASI = _json.loads(os.environ.get("KURASI_TERMS_JSON", "") or "[]")
    if not isinstance(KATA_KURASI, list):
        KATA_KURASI = []
except _json.JSONDecodeError:
    KATA_KURASI = []
if not KATA_KURASI:
    KATA_KURASI = ["agen", "mitra", "keagenan"]

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
RAG_MODEL = os.environ.get("RAG_MODEL", "qwen2.5:1.5b")
# Batas token keluaran LLM (bisa diatur tanpa ubah kode). Terlalu kecil =
# JSON terpotong -> parse gagal -> fallback. Retry memakai 2x batas ini.
LLM_NUM_PREDICT = int(os.environ.get("LLM_NUM_PREDICT", "700"))
# keep_alive Ollama: Nyalakan HANYA bila RAM cukup (menahan model ~1,2 GB
# di RAM; hemat ~9 dtk load ulang). Kosong = default bawaan Ollama.
LLM_KEEP_ALIVE = os.environ.get("LLM_KEEP_ALIVE", "").strip()

# --- MCP ------------------------------------------------------------------
# Transport HTTP hanya untuk jaringan tepercaya; tetap wajib token sesi.
MCP_HTTP_HOST = os.environ.get("MCP_HTTP_HOST", "127.0.0.1")
MCP_HTTP_PORT = int(os.environ.get("MCP_HTTP_PORT", "8799"))
# Token bucket per token sesi. 60/menit dengan burst 20 cukup untuk agen
# interaktif, tetapi menahan loop tak terkendali.
MCP_RATE_PER_MINUTE = float(os.environ.get("MCP_RATE_PER_MINUTE", "60"))
MCP_RATE_BURST = int(os.environ.get("MCP_RATE_BURST", "20"))

# --- Outbound (default mati) ------------------------------------------------
# Webhook hanya boleh ke origin di allowlist. Kosong = semua ditolak.
OUTBOUND_WEBHOOK_ALLOWLIST = os.environ.get("OUTBOUND_WEBHOOK_ALLOWLIST", "").strip()
OUTBOUND_WEBHOOK_SECRET = os.environ.get("OUTBOUND_WEBHOOK_SECRET", "").strip()
OUTBOUND_TIMEOUT_SECONDS = float(os.environ.get("OUTBOUND_TIMEOUT_SECONDS", "5"))

# --- Akun demo (/demo) ------------------------------------------------------
# Password demo TIDAK punya nilai bawaan: hanya dari env. Tanpa env, seed
# demo dilewati dan endpoint demo-login menolak 503. Email boleh default
# (bukan rahasia); password wajib eksplisit.


def demo_akun(peran):
    """Kredensial demo untuk peran 'admin'/'publik' dari env, atau None.

    Dibaca saat dipanggil (bukan konstanta import) supaya perubahan env
    langsung berlaku dan tes bisa monkeypatch environment.
    """
    prefix = {"admin": "ONPREM_DEMO_ADMIN", "publik": "ONPREM_DEMO_PUBLIC"}.get(peran)
    if prefix is None:
        return None
    password = os.environ.get(f"{prefix}_PASSWORD", "").strip()
    if not password:
        return None
    email_default = "admin@onprem.local" if peran == "admin" else "publik@onprem.local"
    email = os.environ.get(f"{prefix}_EMAIL", "").strip() or email_default
    return email, password


# Identitas toko pada PDF penawaran. Bukan rahasia, aman diubah.
COMPANY_NAME = os.environ.get("COMPANY_NAME", "Toko Bahan Bangunan")
COMPANY_ADDRESS = os.environ.get("COMPANY_ADDRESS", "")
COMPANY_PHONE = os.environ.get("COMPANY_PHONE", "")
