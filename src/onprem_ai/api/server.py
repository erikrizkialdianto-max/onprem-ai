"""
API HTTP (FastAPI).

Jalankan:  python -m onprem_ai serve
Dokumentasi interaktif: http://127.0.0.1:8788/docs

Aturan akses:
- /health                      publik
- /auth/login                  publik (dibatasi 5 kegagalan/menit per IP)
- /auth/me, /auth/logout       butuh Bearer token
- /ask, /classify, /documents  butuh Bearer token
- /audit                       hanya role admin

Tier TIDAK diambil dari body request. Tier berasal dari role user yang login.
"""

import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from onprem_ai import __version__, settings
from onprem_ai.auth import service as auth
from onprem_ai.db import connection, repository
from onprem_ai.nlp import model as nlp
from onprem_ai.rag import acl, answer, generate, store

BATAS_LOGIN = 5
JENDELA_LOGIN = 60  # detik
_gagal = {}  # ip -> [timestamp kegagalan, ...]


def _login_diizinkan(ip):
    """Batasi hanya percobaan GAGAL; login sukses tidak menghabiskan kuota."""
    sekarang = time.time()
    riwayat = [t for t in _gagal.get(ip, []) if sekarang - t < JENDELA_LOGIN]
    if riwayat:
        _gagal[ip] = riwayat
    else:
        _gagal.pop(ip, None)
    return len(riwayat) < BATAS_LOGIN


def _catat_gagal(ip):
    _gagal.setdefault(ip, []).append(time.time())


@asynccontextmanager
async def lifespan(app):
    if not settings.DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL wajib diisi untuk menjalankan API. Lihat .env.example."
        )
    if not connection.sehat():
        raise RuntimeError(
            f"PostgreSQL tidak bisa dihubungi: {settings.DATABASE_URL}. "
            "Jalankan database lalu: python -m onprem_ai db migrate"
        )
    acl.set_tier_map(repository.dokumen_tier())
    yield
    store.tutup()


app = FastAPI(
    title="On-Prem AI",
    version=__version__,
    description=(
        "Asisten dokumen lokal dengan ACL per tier + klasifikasi teks. "
        "Semua data tetap di mesin ini."
    ),
    lifespan=lifespan,
)


# --- Model request ---------------------------------------------------------


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class AskBody(BaseModel):
    pertanyaan: str = Field(min_length=1, max_length=1000)
    k: int = Field(default=4, ge=1, le=10)
    mode: Literal["ekstraktif", "llm"] = "ekstraktif"
    # Diterima hanya supaya bisa ditolak dengan jelas. Tier tidak boleh dari body.
    user_tier: str | None = None


class KlasifikasiBody(BaseModel):
    teks: str = Field(min_length=1, max_length=2000)


# --- Autentikasi -----------------------------------------------------------


def _token(request: Request):
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    return header[7:].strip() or None


def pengguna_sekarang(request: Request):
    token = _token(request)
    user = auth.user_dari_token(token) if token else None
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Token tidak valid atau sesi sudah berakhir.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def hanya_admin(user=Depends(pengguna_sekarang)):
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Butuh role admin.")
    return user


# --- Endpoint --------------------------------------------------------------


DEMO_UI = Path(__file__).parent / "static" / "demo.html"


@app.get("/demo", include_in_schema=False)
def demo():
    """Halaman demo ACL (HTML statis, tanpa CDN). Membandingkan public vs admin."""
    return FileResponse(DEMO_UI, media_type="text/html")


@app.get("/", include_in_schema=False)
def akar():
    return FileResponse(DEMO_UI, media_type="text/html")


@app.get("/health")
def health():
    return {
        "ok": True,
        "layanan": "onprem-ai",
        "versi": __version__,
        "db": connection.sehat(),
        "qdrant": "server" if settings.QDRANT_URL else "lokal",
        "qdrant_siap": answer.siap(),
        "acl": True,
    }


@app.post("/auth/login")
def login(body: LoginBody, request: Request):
    ip = request.client.host if request.client else "?"
    if not _login_diizinkan(ip):
        raise HTTPException(
            status_code=429,
            detail="Terlalu banyak percobaan login. Coba lagi sebentar.",
        )
    sesi = auth.login(
        body.email,
        body.password,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
    )
    if not sesi:
        _catat_gagal(ip)
        raise HTTPException(status_code=401, detail="Email atau password salah.")
    _gagal.pop(ip, None)
    return {"ok": True, **sesi}


@app.post("/auth/logout")
def logout(request: Request, user=Depends(pengguna_sekarang)):
    auth.logout(_token(request))
    return {"ok": True, "pesan": "Sesi dicabut."}


@app.get("/auth/me")
def me(user=Depends(pengguna_sekarang)):
    return {
        "ok": True,
        "email": user["email"],
        "role": user["role"],
        "tier": user["tier"],
        "expires_at": user["expires_at"],
    }


@app.get("/documents")
def documents(user=Depends(pengguna_sekarang)):
    tier = acl.tier_terlihat(user["tier"])
    baris = repository.daftar_dokumen(tier)
    return {
        "ok": True,
        "user_tier": user["tier"],
        "dokumen": [
            {
                "sumber": b["source_file"],
                "judul": b["title"],
                "tier": b["access_tier"],
                "pemilik": b["owner"],
                "klasifikasi": b["classification"],
                "berlaku_sampai": b["valid_until"],
                "diperbarui": b["updated_at"],
            }
            for b in baris
        ],
    }


@app.post("/ask")
def ask(body: AskBody, user=Depends(pengguna_sekarang)):
    if body.user_tier is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "user_tier tidak boleh dikirim dari body. Tier ditentukan dari "
                "role akun yang login."
            ),
        )

    # Muat ulang kebijakan supaya perubahan tier langsung berlaku.
    acl.set_tier_map(repository.dokumen_tier())

    try:
        if body.mode == "llm":
            hasil = generate.jawab_llm(
                body.pertanyaan, k=body.k, user_tier=user["tier"]
            )
            teks, disensor = acl.redaksi(hasil.get("jawaban") or "")
            hasil["jawaban"] = teks
            hasil["diredaksi"] = disensor
            hasil["user_tier"] = user["tier"]
            return hasil
        return answer.ask(
            body.pertanyaan,
            user_tier=user["tier"],
            k=body.k,
            pengguna=user,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SystemExit as exc:  # generator LLM memakai SystemExit
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/classify")
def klasifikasi(body: KlasifikasiBody, user=Depends(pengguna_sekarang)):
    try:
        hasil = nlp.klasifikasi(body.teks)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"ok": True, "teks": body.teks, **hasil}


@app.get("/audit")
def audit_terakhir(batas: int = 20, user=Depends(hanya_admin)):
    batas = max(1, min(batas, 200))
    baris = repository.audit_terakhir(batas)
    return {
        "ok": True,
        "jumlah": len(baris),
        "peristiwa": [
            {
                "waktu": b["ts"],
                "pengguna": b["user_email"],
                "role": b["role"],
                "pertanyaan": b["question"],
                "hasil": b["outcome"],
                "alasan": b["reason"],
                "sumber": b["sources"],
                "skor": b["top_score"],
                "ms": b["latency_ms"],
            }
            for b in baris
        ],
    }
