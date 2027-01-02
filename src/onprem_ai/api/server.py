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
- approve/reject/execute aksi  role admin/approver, bukan pemohon

Tier TIDAK diambil dari body request. Tier berasal dari role user yang login.
"""

import json
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from psycopg import errors as pg_errors
from pydantic import BaseModel, Field

from onprem_ai import __version__, observability, settings
from onprem_ai.auth import service as auth
from onprem_ai.compliance import approval
from onprem_ai.compliance import service as compliance
from onprem_ai.db import connection, repository
from onprem_ai.nlp import model as nlp
from onprem_ai.outbound import executor as outbound
from onprem_ai.rag import acl, answer, generate, store

BATAS_LOGIN = 5
JENDELA_LOGIN = 60  # detik


def _login_diizinkan(ip):
    """Batasi hanya percobaan GAGAL; login sukses tidak menghabiskan kuota.

    Hitungan ada di tabel `login_failure`, bukan memori proses, sehingga
    bertahan setelah restart dan sama di semua worker.
    """
    return repository.jumlah_gagal_login(ip, JENDELA_LOGIN) < BATAS_LOGIN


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

_logger_akses = observability.pasang_logging().getChild("akses")


@app.middleware("http")
async def middleware_observabilitas(request: Request, call_next):
    """Request-id, log JSON satu baris per request, dan metrik latensi.

    Tidak mengubah respons selain menambah header X-Request-ID. Kegagalan
    pencatatan metrik tidak boleh menggagalkan request.
    """
    request_id = observability.buat_request_id(request.headers.get("x-request-id"))
    observability.request_id_var.set(request_id)
    mulai = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        latensi_ms = (time.perf_counter() - mulai) * 1000
        route = request.scope.get("route")
        rute = getattr(route, "path", None) or request.url.path[:80]
        try:
            observability.catat_metrik(rute, status, latensi_ms)
        except Exception:  # noqa: BLE001 — metrik tidak boleh mematikan request
            pass
        _logger_akses.info(
            "request",
            extra={
                "rute": rute,
                "status": status,
                "latensi_ms": round(latensi_ms, 1),
                "metode": request.method,
            },
        )


# --- Model request ---------------------------------------------------------


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class RiwayatPesan(BaseModel):
    peran: Literal["pelanggan", "asisten", "user", "assistant"]
    teks: str = Field(min_length=1, max_length=500)


class AskBody(BaseModel):
    pertanyaan: str = Field(min_length=1, max_length=1000)
    k: int = Field(default=3, ge=1, le=10)
    mode: Literal["ekstraktif", "llm"] = "ekstraktif"
    # Konteks percakapan untuk pertanyaan lanjutan (maks 6 pesan). Riwayat
    # tidak mengubah tier/retrieval — hanya konteks prompt mode LLM.
    riwayat: list[RiwayatPesan] | None = Field(default=None, max_length=6)
    # Intent dari pemanggil terpercaya (mis. klasifikasi CakraInbox).
    # Hanya dipakai mode llm; nilai "komplain" membuat jawaban berhenti di
    # handover manusia — tidak pernah membuka akses (aman bila dispoof).
    intent: str | None = Field(default=None, max_length=32)
    # Diterima hanya supaya bisa ditolak dengan jelas. Tier tidak boleh dari body.
    user_tier: str | None = None


class TierBody(BaseModel):
    tier: Literal["public", "restricted"]


class KlasifikasiBody(BaseModel):
    teks: str = Field(min_length=1, max_length=2000)


class ComplianceBody(BaseModel):
    laporan: str = Field(min_length=20, max_length=20000)


class DeviasiBody(BaseModel):
    finding_id: int = Field(gt=0)
    owner_email: str = Field(min_length=3, max_length=320)
    due_date: date | None = None


class TindakLanjutBody(BaseModel):
    catatan: str = Field(min_length=3, max_length=2000)
    status: Literal["acknowledged", "resolved"]


class AksiBody(BaseModel):
    action_type: str = Field(min_length=3, max_length=100)
    payload: dict = Field(default_factory=dict)
    reason: str = Field(min_length=3, max_length=1000)


class KeputusanBody(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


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


def hanya_persetuju(user=Depends(pengguna_sekarang)):
    """Admin sistem atau approver khusus persetujuan aksi."""
    if not approval.boleh_menyetujui_role(user["role"]):
        raise HTTPException(status_code=403, detail="Butuh role admin/approver.")
    return user


def _tenant(user):
    """Tenant selalu dari akun, tidak pernah dari body/header."""
    return user.get("tenant_id") or acl.DEFAULT_TENANT


# --- Endpoint --------------------------------------------------------------


DEMO_UI = Path(__file__).parent / "static" / "demo.html"


@app.get("/demo", include_in_schema=False)
def demo():
    """Halaman demo ACL (HTML statis, tanpa CDN). Membandingkan public vs admin."""
    return FileResponse(DEMO_UI, media_type="text/html")


class DemoLoginBody(BaseModel):
    peran: str = Field(pattern=r"^(admin|publik)$")


@app.post("/demo/login", include_in_schema=False)
def demo_login(body: DemoLoginBody, request: Request):
    """Login demo server-side: kredensial demo dibaca dari env di server dan
    tidak pernah dikirim ke browser. Hanya untuk klien loopback."""
    ip = request.client.host if request.client else "?"
    if ip not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(status_code=403, detail="Login demo hanya dari localhost.")
    kredensial = settings.demo_akun(body.peran)
    if kredensial is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Akun demo belum diatur di server "
                f"(env ONPREM_DEMO_{body.peran.upper()}_PASSWORD kosong)."
            ),
        )
    if not _login_diizinkan(ip):
        raise HTTPException(status_code=429, detail="Terlalu banyak percobaan login.")
    email, password = kredensial
    sesi = auth.login(
        email, password, ip=ip, user_agent=request.headers.get("user-agent")
    )
    if not sesi:
        repository.catat_gagal_login(ip)
        raise HTTPException(status_code=401, detail="Login demo gagal.")
    repository.hapus_gagal_login(ip)
    return {"ok": True, **sesi}


@app.get("/", include_in_schema=False)
def akar():
    return FileResponse(DEMO_UI, media_type="text/html")


@app.get("/health")
def health():
    metrik = observability.ringkasan_metrik()
    return {
        "ok": True,
        "layanan": "onprem-ai",
        "versi": __version__,
        "db": connection.sehat(),
        "qdrant": "server" if settings.QDRANT_URL else "lokal",
        "qdrant_siap": answer.siap(),
        "acl": True,
        "uptime_s": metrik["uptime_s"],
        "total_request": metrik["total_request"],
    }


@app.get("/metrics", include_in_schema=False)
def metrics():
    """Hitungan agregat per proses (tanpa data sensitif): status, rute, latensi."""
    return observability.ringkasan_metrik()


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
        repository.catat_gagal_login(ip)
        raise HTTPException(status_code=401, detail="Email atau password salah.")
    repository.hapus_gagal_login(ip)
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
        "tenant_id": _tenant(user),
        "expires_at": user["expires_at"],
    }


@app.get("/documents")
def documents(user=Depends(pengguna_sekarang)):
    tier = acl.tier_terlihat(user["tier"])
    baris = repository.daftar_dokumen(tier, _tenant(user))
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


@app.patch("/documents/{sumber}/tier")
def ubah_tier_dokumen(sumber: str, body: TierBody, user=Depends(hanya_admin)):
    """Ubah tier dokumen tanpa re-ingest.

    Urutan: PostgreSQL dulu (sumber kebenaran), lalu payload Qdrant. Kalau
    sinkronisasi Qdrant gagal, jawaban tetap fail-closed karena veto akhir
    membaca PostgreSQL; pengguna mendapat 503 yang menyebut status parsial.
    """
    hasil = repository.ubah_tier_dokumen(sumber, body.tier, _tenant(user))
    if not hasil:
        raise HTTPException(
            status_code=404,
            detail=f"Dokumen '{sumber}' tidak terdaftar di PostgreSQL.",
        )

    tenant = _tenant(user)
    acl.set_tier_map(repository.dokumen_tier(tenant), tenant)

    try:
        titik = store.set_tier_dokumen(sumber, body.tier, tenant)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail=(
                f"PostgreSQL sudah diubah ke '{body.tier}', tetapi sinkronisasi "
                f"payload Qdrant gagal: {exc}. Jawaban tetap fail-closed sampai "
                "sinkronisasi berhasil."
            ),
        ) from exc

    repository.catat_ubah_tier(
        sumber,
        hasil["tier_lama"],
        hasil["tier_baru"],
        oleh=user["email"],
        role=user["role"],
        titik_qdrant=titik,
        tenant_id=tenant,
    )
    return {
        "ok": True,
        "sumber": hasil["source_file"],
        "tier_lama": hasil["tier_lama"],
        "tier": hasil["tier_baru"],
        "titik_qdrant": titik,
        "diperbarui": hasil["updated_at"],
    }


PESAN_FALLBACK_AMAN = "Baik Kak, mohon ditunggu ya, kami cek dulu ke tim terkait."


def _pesan_aman_fallback(alasan: str, user_tier: str, durasi_s: float) -> dict:
    """Respons saat LLM gagal: pesan aman + penanda, BUKAN teks chunk."""
    return {
        "ok": False,
        "mode": "llm",
        "fallback": "pesan-aman",
        "fallback_alasan": alasan[:300],
        "fallback_durasi_s": durasi_s,
        "ditolak": True,
        "handover": True,
        "alasan": "llm-gagal",
        "jawaban": PESAN_FALLBACK_AMAN,
        "sitasi": [],
        "skor_teratas": 0,
        "user_tier": user_tier,
        "diredaksi": 0,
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
    tenant = _tenant(user)
    acl.set_tier_map(repository.dokumen_tier(tenant), tenant)

    mulai_llm = time.perf_counter()
    try:
        if body.mode == "llm":
            hasil = generate.jawab_llm(
                body.pertanyaan,
                k=body.k,
                user_tier=user["tier"],
                pengguna=user,
                tenant_id=tenant,
                riwayat=[pesan.model_dump() for pesan in (body.riwayat or [])],
                intent=body.intent,
            )
            teks, disensor = acl.redaksi(hasil.get("jawaban") or "")
            hasil["jawaban"] = teks
            hasil["diredaksi"] = int(hasil.get("diredaksi") or 0) + disensor
            hasil["user_tier"] = user["tier"]
            return hasil
        return answer.ask(
            body.pertanyaan,
            user_tier=user["tier"],
            k=body.k,
            pengguna=user,
            tenant_id=tenant,
        )
    except (RuntimeError, SystemExit) as exc:
        durasi_s = (
            round(time.perf_counter() - mulai_llm, 1) if body.mode == "llm" else 0
        )
        # Error asli WAJIB terlihat di log: jenis, pesan, durasi.
        _logger_akses.error(
            "llm gagal",
            extra={
                "galat": f"{type(exc).__name__}: {exc}",
                "durasi_ms": durasi_s * 1000,
                "mode_llm": body.mode,
            },
        )
        if body.mode != "llm":
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        # Fallback aman: JANGAN jadikan teks chunk sebagai jawaban. Pesan
        # serah standar + penanda fallback (klien wajib menandainya di UI).
        return _pesan_aman_fallback(str(exc), user["tier"], durasi_s)


@app.post("/ask/stream")
def ask_stream(body: AskBody, user=Depends(pengguna_sekarang)):
    """Jawaban LLM sebagai Server-Sent Events: meta -> delta* -> selesai.

    Hanya untuk mode "llm". Mode ekstraktif sudah instan, tidak perlu stream.
    Token tidak boleh dikirim dari body, sama seperti /ask.
    """
    if body.user_tier is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "user_tier tidak boleh dikirim dari body. Tier ditentukan dari "
                "role akun yang login."
            ),
        )
    if body.mode != "llm":
        raise HTTPException(
            status_code=400,
            detail="Streaming hanya tersedia untuk mode 'llm'.",
        )

    tenant = _tenant(user)
    acl.set_tier_map(repository.dokumen_tier(tenant), tenant)

    def acara():
        try:
            for ev in generate.alirkan_llm(
                body.pertanyaan,
                k=body.k,
                user_tier=user["tier"],
                pengguna=user,
                channel="api-stream",
                tenant_id=tenant,
                riwayat=[pesan.model_dump() for pesan in (body.riwayat or [])],
                intent=body.intent,
            ):
                yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'], ensure_ascii=False)}\n\n"
        except RuntimeError as exc:
            pesan = json.dumps({"pesan": str(exc)}, ensure_ascii=False)
            yield f"event: galat\ndata: {pesan}\n\n"

    return StreamingResponse(
        acara(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
    baris = repository.audit_terakhir(batas, _tenant(user))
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


# --- Kepatuhan SOP ---------------------------------------------------------


def _boleh_lihat_check(cek, user):
    return user["role"] == "admin" or cek["user_email"] == user["email"]


@app.post("/compliance/check")
def compliance_check(body: ComplianceBody, user=Depends(pengguna_sekarang)):
    """Periksa satu laporan terhadap aturan SOP yang disetujui manusia."""
    tenant = _tenant(user)
    acl.set_tier_map(repository.dokumen_tier(tenant), tenant)
    mulai = time.perf_counter()
    hasil = compliance.periksa(body.laporan, user["tier"])
    latensi = int((time.perf_counter() - mulai) * 1000)
    simpan = repository.simpan_compliance_check(
        user_email=user["email"],
        role=user["role"],
        laporan=body.laporan,
        engine="rule",
        temuan=hasil["temuan"],
        latency_ms=latensi,
        tenant_id=tenant,
    )
    hasil["temuan"] = simpan["temuan"]
    hasil["check_id"] = simpan["id"]
    hasil["ts"] = simpan["ts"]
    hasil["latency_ms"] = latensi
    if not hasil["jumlah_aturan"]:
        hasil["catatan"] = (
            "Tidak ada aturan yang boleh diakses tier ini. "
            "Pastikan rules.json dan tabel document sudah diisi."
        )
    return {"ok": True, **hasil}


@app.get("/compliance/checks")
def compliance_checks(batas: int = 20, user=Depends(pengguna_sekarang)):
    batas = max(1, min(batas, 100))
    email = None if user["role"] == "admin" else user["email"]
    baris = repository.daftar_compliance_checks(batas, email, _tenant(user))
    return {
        "ok": True,
        "jumlah": len(baris),
        "pemeriksaan": [
            {
                "id": b["id"],
                "waktu": b["ts"],
                "pengguna": b["user_email"],
                "role": b["role"],
                "engine": b["engine"],
                "jumlah_temuan": b["jumlah_temuan"],
                "ms": b["latency_ms"],
            }
            for b in baris
        ],
    }


@app.get("/compliance/checks/{check_id}")
def compliance_detail(check_id: int, user=Depends(pengguna_sekarang)):
    tenant = _tenant(user)
    cek = repository.ambil_compliance_check(check_id, tenant)
    if not cek:
        raise HTTPException(status_code=404, detail="Pemeriksaan tidak ditemukan.")
    if not _boleh_lihat_check(cek, user):
        raise HTTPException(
            status_code=403,
            detail="Tidak boleh melihat pemeriksaan ini.",
        )
    temuan = repository.ambil_findings(check_id, tenant)
    return {
        "ok": True,
        "id": cek["id"],
        "waktu": cek["ts"],
        "pengguna": cek["user_email"],
        "engine": cek["engine"],
        "laporan": cek["laporan"],
        "temuan": temuan,
    }


@app.post("/deviations")
def buat_deviasi(body: DeviasiBody, user=Depends(pengguna_sekarang)):
    tenant = _tenant(user)
    finding = repository.ambil_finding(body.finding_id, tenant)
    if not finding:
        raise HTTPException(status_code=404, detail="Temuan tidak ditemukan.")
    tier_boleh = acl.tier_terlihat(user["tier"])
    if acl.tier_dokumen(finding["source_file"], tenant) not in tier_boleh:
        raise HTTPException(
            status_code=403,
            detail="Tidak boleh membuat deviasi dari temuan ini.",
        )
    email = body.owner_email.strip().lower()
    if not auth.EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Format email pemilik tidak valid.")
    if user["role"] != "admin" and email != user["email"].lower():
        raise HTTPException(
            status_code=403,
            detail="Hanya admin yang boleh menugaskan deviasi ke pengguna lain.",
        )
    try:
        dev = repository.buat_deviasi(
            body.finding_id, email, body.due_date, user["email"], tenant
        )
    except pg_errors.UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="Temuan ini sudah memiliki deviasi.",
        ) from exc
    return {"ok": True, "deviasi": dev}


@app.get("/deviations")
def daftar_deviasi(
    status: Literal["open", "acknowledged", "resolved"] | None = None,
    user=Depends(pengguna_sekarang),
):
    email = None if user["role"] == "admin" else user["email"]
    baris = repository.daftar_deviasi(status, email, _tenant(user))
    return {
        "ok": True,
        "jumlah": len(baris),
        "deviasi": [
            {
                "id": b["id"],
                "finding_id": b["finding_id"],
                "rule_id": b["rule_id"],
                "severity": b["severity"],
                "source_file": b["source_file"],
                "section": b["section_title"],
                "owner": b["owner_email"],
                "status": b["status"],
                "due_date": b["due_date"],
                "created_at": b["created_at"],
                "resolved_at": b["resolved_at"],
            }
            for b in baris
        ],
    }


@app.post("/deviations/{deviasi_id}/tindak-lanjut")
def tindak_lanjut(
    deviasi_id: int,
    body: TindakLanjutBody,
    user=Depends(pengguna_sekarang),
):
    dev = repository.ambil_deviasi(deviasi_id, _tenant(user))
    if not dev:
        raise HTTPException(status_code=404, detail="Deviasi tidak ditemukan.")
    boleh, alasan = approval.boleh_menindaklanjuti(dev, user)
    if not boleh:
        raise HTTPException(status_code=403, detail=alasan)
    if body.status == "resolved":
        boleh_tutup, alasan_tutup = approval.boleh_menutup_langsung(user)
        if not boleh_tutup:
            raise HTTPException(status_code=403, detail=alasan_tutup)
    try:
        hasil = repository.tindak_lanjut_deviasi(
            deviasi_id, body.catatan, body.status, user["email"], _tenant(user)
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "deviasi": hasil}


# --- Aksi dengan persetujuan manusia --------------------------------------


@app.post("/actions")
def ajukan_aksi(body: AksiBody, user=Depends(pengguna_sekarang)):
    tenant = _tenant(user)
    if body.action_type == "tutup_deviasi":
        deviasi_id = body.payload.get("deviation_id")
        if not isinstance(deviasi_id, int):
            raise HTTPException(
                status_code=400,
                detail="payload.deviation_id wajib berupa integer.",
            )
        dev = repository.ambil_deviasi(deviasi_id, tenant)
        if not dev:
            raise HTTPException(status_code=404, detail="Deviasi tidak ditemukan.")
        tier_boleh = acl.tier_terlihat(user["tier"])
        if acl.tier_dokumen(dev["source_file"], tenant) not in tier_boleh:
            raise HTTPException(
                status_code=403,
                detail="Tidak boleh mengusulkan aksi untuk deviasi ini.",
            )
        if dev["status"] == "resolved":
            raise HTTPException(status_code=409, detail="Deviasi sudah resolved.")
        boleh, alasan = approval.boleh_menindaklanjuti(dev, user)
        if not boleh:
            raise HTTPException(status_code=403, detail=alasan)
    elif outbound.perlu_eksekusi(body.action_type):
        try:
            outbound.validasi(body.action_type, body.payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    aksi = repository.buat_action_request(
        user["email"], body.action_type, body.payload, body.reason, tenant
    )
    return {"ok": True, "aksi": aksi}


@app.get("/actions")
def daftar_aksi(
    status: Literal["pending", "approved", "rejected"] | None = None,
    user=Depends(pengguna_sekarang),
):
    email = None if approval.boleh_menyetujui_role(user["role"]) else user["email"]
    tenant = _tenant(user)
    baris = repository.daftar_action_requests(status, email, tenant)
    return {"ok": True, "jumlah": len(baris), "aksi": baris}


@app.get("/notifications")
def notifikasi(user=Depends(pengguna_sekarang)):
    """Inbox polling: deviasi saya, aksi saya, dan aksi yang menunggu saya.

    Ini bukan push notification. Klien memanggil endpoint ini berkala; tidak
    ada tabel baru, sehingga isinya selalu konsisten dengan tabel sumber.
    """
    data = repository.notifikasi(user["email"], user["role"], _tenant(user))
    return {
        "ok": True,
        "jumlah": {
            "deviasi_terbuka": len(data["deviasi"]),
            "aksi_menunggu": len(data["menunggu"]),
            "perlu_persetujuan": len(data["perlu_persetujuan"]),
        },
        **data,
    }


@app.post("/leads/intake")
def intake_lead(
    teks: str = Body(...),
    user=Depends(pengguna_sekarang),
):
    """Intake lead: klasifikasi, buat aksi, tampilkan draft balasan + slot + quote.

    Alur:
    1. Klasifikasi teks ke 5 label (closing/follow_up/harga/kompetitor/tidak_minat)
    2. Buat action_request dengan action_type sesuai label
    3. Kembalikan detail aksi (status pending) beserta artefak yang bisa dibuat
    """
    # 1. Klasifikasi
    from onprem_ai.nlp import model as nlp

    klasifikasi = nlp.klasifikasi(teks)
    label = klasifikasi.get("label", "follow_up")

    # 2. Validasi payload berdasarkan label
    payload_map = {
        "closing": {"target_id": "lead-closer", "contoh": "Tutup jualan"},
        "follow_up": {"target_id": "lead-follow", "contoh": "Follow-up dalam 3 hari"},
        "harga": {
            "action_type": "buat_penawaran",
            "payload": {
                "pelanggan": {"nama": "Pelanggan Baru", "kontak": "0812"},
                "items": [{"nama": "Produk Umum", "qty": 1, "harga": 100000}],
            },
            "contoh": "Penawaran produk",
        },
        "kompetitor": {"target_id": "lead-competitor", "contoh": "Analisis kompetitor"},
        "tidak_minat": {"target_id": "lead-disengaged", "contoh": "Tidak minat"},
    }

    tenant = _tenant(user)
    payload_info = payload_map.get(label, payload_map["follow_up"])
    action_type = payload_info.get("action_type", "follow_up")
    default_payload = payload_info.get("payload", {})
    contoh = payload_info.get("contoh", "Tindak lanjut")

    # 3. Pastikan payload valid untuk outbound tipe
    if outbound.perlu_eksekusi(action_type) and not default_payload:
        raise HTTPException(
            status_code=400,
            detail=f"Payload wajib untuk aksi {action_type}. Kirim payload lengkap.",
        )

    # 4. Buat action_request
    aksi = repository.buat_action_request(
        user["email"], action_type, default_payload, f"Lead intake: {label}", tenant
    )

    return {
        "ok": True,
        "klasifikasi": label,
        "aksi": {**aksi, "payload": default_payload},
        "contoh": contoh,
        "catatan": f"Lead diklasifikasikan sebagai '{label}'. Aksi berstatus pending; admin lain harus menyetujui sebelum PDF/jadwal dibuat.",
    }


def _putuskan(action_id, decision, body, user):
    tenant = _tenant(user)
    try:
        hasil = repository.putuskan_action_request(
            action_id, decision, user, body.note, tenant
        )
    except ValueError as exc:
        pesan = str(exc)
        if "pending" in pesan:
            kode = 409
        elif "pemohon" in pesan or "admin" in pesan or "approver" in pesan:
            kode = 403
        else:
            kode = 400
        raise HTTPException(status_code=kode, detail=pesan) from exc
    if not hasil:
        raise HTTPException(status_code=404, detail="Aksi tidak ditemukan.")

    # Approval sudah commit. Eksekusi outbound berjalan di luar transaksi:
    # kalau gagal, keputusan tetap sah dan alasannya tersimpan untuk retry.
    if hasil["status"] == "approved" and outbound.perlu_eksekusi(hasil["action_type"]):
        eksekusi = outbound.eksekusi(hasil, user)
        segar = repository.ambil_action_request(action_id, tenant)
        if segar:
            hasil = {**segar, "eksekusi": eksekusi}
    return {"ok": True, "aksi": hasil}


@app.post("/actions/{action_id}/approve")
def setujui_aksi(action_id: int, body: KeputusanBody, user=Depends(hanya_persetuju)):
    return _putuskan(action_id, "approved", body, user)


@app.post("/actions/{action_id}/reject")
def tolak_aksi(action_id: int, body: KeputusanBody, user=Depends(hanya_persetuju)):
    return _putuskan(action_id, "rejected", body, user)


def _boleh_melihat_aksi(aksi, user):
    if approval.boleh_menyetujui_role(user["role"]):
        return True
    pemohon = (aksi.get("requested_by") or "").strip().lower()
    return bool(pemohon) and pemohon == user["email"].strip().lower()


@app.post("/actions/{action_id}/execute")
def eksekusi_aksi(action_id: int, user=Depends(hanya_persetuju)):
    """Retry manual untuk aksi outbound yang disetujui tetapi belum berhasil."""
    tenant = _tenant(user)
    aksi = repository.ambil_action_request(action_id, tenant)
    if not aksi:
        raise HTTPException(status_code=404, detail="Aksi tidak ditemukan.")
    if not outbound.perlu_eksekusi(aksi["action_type"]):
        raise HTTPException(status_code=400, detail="Aksi ini bukan aksi outbound.")
    if aksi["status"] != "approved":
        raise HTTPException(status_code=409, detail="Aksi belum disetujui.")
    try:
        eksekusi = outbound.eksekusi(aksi, user)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    segar = repository.ambil_action_request(action_id, tenant) or aksi
    return {
        "ok": eksekusi["status"] in ("executed", "idempoten", "sudah_dieksekusi"),
        "aksi": {**segar, "eksekusi": eksekusi},
    }


@app.get("/actions/{action_id}")
def detail_aksi(action_id: int, user=Depends(pengguna_sekarang)):
    tenant = _tenant(user)
    aksi = repository.ambil_action_request(action_id, tenant)
    if not aksi:
        raise HTTPException(status_code=404, detail="Aksi tidak ditemukan.")
    if not _boleh_melihat_aksi(aksi, user):
        raise HTTPException(status_code=403, detail="Tidak boleh melihat aksi ini.")
    return {
        "ok": True,
        "aksi": {**aksi, "payload": outbound.payload_aman(aksi)},
        "artefak": outbound.ringkas_artefak(aksi),
    }


@app.get("/actions/{action_id}/penawaran")
def unduh_penawaran(action_id: int, user=Depends(pengguna_sekarang)):
    aksi = repository.ambil_action_request(action_id)
    if not aksi:
        raise HTTPException(status_code=404, detail="Aksi tidak ditemukan.")
    if not _boleh_melihat_aksi(aksi, user):
        raise HTTPException(status_code=403, detail="Tidak boleh melihat aksi ini.")
    penawaran = repository.ambil_penawaran(action_id)
    if not penawaran:
        raise HTTPException(status_code=404, detail="Penawaran belum dibuat.")
    path = Path(penawaran["file_path"])
    if not path.is_file():
        raise HTTPException(status_code=410, detail="Berkas penawaran hilang.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"penawaran-{penawaran['nomor']}.pdf",
    )


@app.get("/actions/{action_id}/jadwal")
def unduh_jadwal(action_id: int, user=Depends(pengguna_sekarang)):
    aksi = repository.ambil_action_request(action_id)
    if not aksi:
        raise HTTPException(status_code=404, detail="Aksi tidak ditemukan.")
    if not _boleh_melihat_aksi(aksi, user):
        raise HTTPException(status_code=403, detail="Tidak boleh melihat aksi ini.")
    jadwal = repository.ambil_jadwal(action_id)
    if not jadwal:
        raise HTTPException(status_code=404, detail="Jadwal belum dibuat.")
    path = Path(jadwal["ics_path"])
    if not path.is_file():
        raise HTTPException(status_code=410, detail="Berkas jadwal hilang.")
    return FileResponse(
        path,
        media_type="text/calendar",
        filename=f"kunjungan-{action_id}.ics",
    )
