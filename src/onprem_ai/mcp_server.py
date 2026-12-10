"""
MCP server yang membungkus service layer onprem-ai.

Jalankan:
    python -m onprem_ai mcp
    python -m onprem_ai mcp --transport streamable-http --host 127.0.0.1 --port 8799
    # atau, setelah paket terpasang:
    onprem-ai-mcp

Tiga tool yang diekspos:

1. ``search_internal_sop``   -> RAG + ACL + veto akhir, sama seperti POST /ask
2. ``classify_lead_or_message`` -> model klasifikasi lokal, sama seperti /classify
3. ``propose_automated_action`` -> hanya MENGAJUKAN aksi pending; tidak pernah
   mengeksekusi. Persetujuan tetap dilakukan manusia lewat /actions/{id}/approve.

Kenapa memanggil service layer, bukan HTTP loopback? Supaya tidak ada server
tambahan yang harus hidup dan tidak ada token yang dikirim lewat jaringan.
Token tetap diverifikasi ke tabel session; tier selalu berasal dari token,
bukan dari argumen tool.

Batas jujur:
- Transport: stdio (default), SSE, atau streamable-http. Belum ada OAuth;
  autentikasi tetap token sesi. Rate limit token bucket per token disimpan di
  PostgreSQL, jadi berlaku lintas worker dan bertahan setelah restart.
- Token terlihat oleh klien MCP dan model. Pakai akun demo/terbatas, jangan
  token admin produksi.
- ``propose_automated_action`` tidak menjalankan aksi apa pun; executor tetap
  terpisah dan manusia yang menyetujui.
"""

from __future__ import annotations

import argparse
import hashlib
from typing import Any

from mcp.server.mcpserver import MCPServer

from onprem_ai import __version__, ratelimit, settings
from onprem_ai.auth import service as auth
from onprem_ai.compliance import approval
from onprem_ai.db import connection, repository
from onprem_ai.nlp import model as nlp
from onprem_ai.outbound import executor as outbound
from onprem_ai.rag import acl, answer, store

INSTRUKSI = """
Server ini memberi agen akses baca ke dokumen internal dan satu jalur aksi
yang aman. Aturan yang harus dipatuhi agen:

- Selalu kirim token sesi yang valid. Tier dokumen ditentukan dari token,
  bukan dari argumen.
- Jika search_internal_sop mengembalikan ditolak=true, jangan mengarang
  jawaban. Sampaikan bahwa informasinya tidak ditemukan.
- propose_automated_action hanya membuat antrean persetujuan. Jangan bilang
  aksi sudah dijalankan; statusnya masih pending sampai admin menyetujui.
- Jangan menampilkan token di jawaban akhir.
""".strip()


class Gagal(ValueError):
    """Kesalahan yang aman ditampilkan ke klien MCP."""


mcp = MCPServer(
    name="onprem-ai",
    title="On-Prem AI",
    version=__version__,
    instructions=INSTRUKSI,
)


def buat_pembatas():
    """Pembatas lintas worker bila PostgreSQL tersedia, selain itu in-memory.

    MCP mewajibkan DATABASE_URL, jadi jalur produksi selalu memakai tabel
    `rate_limit_bucket`; kelas in-memory dipakai untuk tes tanpa database.
    """
    kelas = (
        ratelimit.PostgresTokenBucket
        if settings.DATABASE_URL
        else ratelimit.TokenBucket
    )
    return kelas(
        rate_per_menit=settings.MCP_RATE_PER_MINUTE,
        burst=settings.MCP_RATE_BURST,
    )


_pembatas = buat_pembatas()


def _kunci_laju(token: str) -> str:
    """Kunci bucket: hash token, bukan token mentah (jangan simpan rahasia)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


def _pengguna(token: str) -> dict:
    """Verifikasi token dan kembalikan identitas + tier. Fail-closed."""
    if not settings.DATABASE_URL:
        raise Gagal("DATABASE_URL belum diisi; MCP butuh PostgreSQL untuk sesi.")
    token = (token or "").strip()
    if not token:
        raise Gagal("Token wajib diisi.")

    # Batasi sebelum lookup database: token palsu pun tidak bisa dipakai
    # untuk brute force tanpa terkena kuota.
    try:
        diizinkan, tunggu = _pembatas.izinkan(_kunci_laju(token))
    except Exception as exc:  # noqa: BLE001 - fail-closed, jangan fail-open
        raise Gagal(f"Pembatas laju tidak tersedia: {exc}") from exc
    if not diizinkan:
        raise Gagal(f"Terlalu banyak permintaan. Coba lagi dalam {tunggu:.0f} detik.")

    user = auth.user_dari_token(token)
    if not user:
        raise Gagal("Token tidak valid atau sesi sudah berakhir.")
    # Sama seperti API: muat ulang tier supaya perubahan PATCH langsung berlaku.
    acl.set_tier_map(repository.dokumen_tier())
    return user


def _hasil_gagal(exc: Exception) -> dict[str, Any]:
    return {"ok": False, "error": str(exc)}


@mcp.tool(
    description=(
        "Cari jawaban di SOP/dokumen internal. Mematuhi ACL tier dari token: "
        "akun public tidak bisa melihat dokumen restricted. Mengembalikan "
        "jawaban + sitasi, atau ditolak=true bila bukti tidak cukup."
    )
)
def search_internal_sop(pertanyaan: str, token: str, k: int = 4) -> dict[str, Any]:
    """Jawab pertanyaan dari dokumen internal dengan sitasi dan ACL."""
    try:
        pertanyaan = (pertanyaan or "").strip()
        if not pertanyaan:
            raise Gagal("Pertanyaan wajib diisi.")
        if not 1 <= k <= 10:
            raise Gagal("k harus antara 1 dan 10.")
        user = _pengguna(token)
        hasil = answer.ask(
            pertanyaan,
            user_tier=user["tier"],
            k=k,
            pengguna=user,
            channel="mcp",
        )
        return {"ok": True, "tool": "search_internal_sop", **hasil}
    except Gagal as exc:
        return _hasil_gagal(exc)
    except RuntimeError as exc:
        # Infrastruktur belum siap (Qdrant/DB). Jangan menyamar sebagai kosong.
        return _hasil_gagal(exc)


@mcp.tool(
    description=(
        "Klasifikasi pesan/lead menjadi closing, follow_up, harga, kompetitor, "
        "atau tidak_minat. Model lokal CPU; tidak mengirim data ke cloud."
    )
)
def classify_lead_or_message(teks: str, token: str) -> dict[str, Any]:
    """Klasifikasi intent satu pesan dengan model lokal."""
    try:
        teks = (teks or "").strip()
        if not teks:
            raise Gagal("Teks wajib diisi.")
        user = _pengguna(token)
        hasil = nlp.klasifikasi(teks)
        return {
            "ok": True,
            "tool": "classify_lead_or_message",
            "oleh": user["email"],
            **hasil,
        }
    except Gagal as exc:
        return _hasil_gagal(exc)
    except FileNotFoundError as exc:
        return _hasil_gagal(exc)


@mcp.tool(
    description=(
        "Ajukan aksi ke antrean human-in-the-loop. Aksi TIDAK dieksekusi; "
        "statusnya pending sampai admin lain menyetujui. Untuk action_type "
        "'tutup_deviasi', target_id adalah id deviasi dan aturan tier/pemilik "
        "deviasi tetap berlaku. Untuk 'buat_penawaran', 'jadwalkan_kunjungan', "
        "atau 'kirim_webhook', kirim payload objek yang sama seperti POST "
        "/actions; payload divalidasi sebelum masuk antrean."
    )
)
def propose_automated_action(
    action_type: str,
    target_id: str,
    reason: str,
    token: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Buat action_request berstatus pending, tanpa eksekusi."""
    try:
        user = _pengguna(token)
        action_type = (action_type or "").strip()
        target_id = (target_id or "").strip()
        reason = (reason or "").strip()
        if len(action_type) < 3:
            raise Gagal("action_type minimal 3 karakter.")
        if not target_id:
            raise Gagal("target_id wajib diisi.")
        if len(reason) < 3:
            raise Gagal("reason minimal 3 karakter.")

        if action_type == "tutup_deviasi":
            try:
                deviasi_id = int(target_id)
            except ValueError as exc:
                raise Gagal("target_id untuk tutup_deviasi harus id integer.") from exc
            dev = repository.ambil_deviasi(deviasi_id)
            if not dev:
                raise Gagal(f"Deviasi {deviasi_id} tidak ditemukan.")
            tier_boleh = acl.tier_terlihat(user["tier"])
            if acl.tier_dokumen(dev["source_file"]) not in tier_boleh:
                raise Gagal("Tidak boleh mengusulkan aksi untuk deviasi ini.")
            if dev["status"] == "resolved":
                raise Gagal("Deviasi sudah resolved.")
            boleh, alasan = approval.boleh_menindaklanjuti(dev, user)
            if not boleh:
                raise Gagal(alasan or "Tidak boleh menindaklanjuti deviasi ini.")
            payload = {"deviation_id": deviasi_id}
        elif outbound.perlu_eksekusi(action_type):
            if not isinstance(payload, dict) or not payload:
                raise Gagal(f"payload wajib diisi untuk aksi {action_type}.")
            try:
                outbound.validasi(action_type, payload)
            except ValueError as exc:
                raise Gagal(str(exc)) from exc
        else:
            payload = {"target_id": target_id}

        aksi = repository.buat_action_request(
            user["email"], action_type, payload, reason
        )
        return {
            "ok": True,
            "tool": "propose_automated_action",
            "catatan": (
                "Aksi hanya diajukan. Belum dieksekusi; menunggu persetujuan "
                "admin lewat POST /actions/{id}/approve."
            ),
            "aksi": aksi,
        }
    except Gagal as exc:
        return _hasil_gagal(exc)


def main(argv: list[str] | None = None) -> None:
    """Titik masuk console script `onprem-ai-mcp`.

    Transport:
        --transport stdio            (default; klien lokal seperti Claude Desktop)
        --transport sse              (HTTP lama)
        --transport streamable-http  (HTTP modern, butuh --host/--port)

    HTTP tidak menambahkan autentikasi sendiri: setiap tool tetap mewajibkan
    token sesi. Jangan expose port ini ke internet publik.
    """
    parser = argparse.ArgumentParser(
        prog="onprem-ai-mcp", description="MCP server onprem-ai"
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default="stdio",
    )
    parser.add_argument("--host", default=settings.MCP_HTTP_HOST)
    parser.add_argument("--port", type=int, default=settings.MCP_HTTP_PORT)
    # parse_known_args supaya aman dipanggil dari test runner yang menyisipkan
    # argumennya sendiri.
    args, _ = parser.parse_known_args(argv)

    if not settings.DATABASE_URL:
        raise SystemExit(
            "DATABASE_URL wajib diisi untuk MCP server. Lihat .env.example."
        )
    if not connection.sehat():
        raise SystemExit(
            f"PostgreSQL tidak bisa dihubungi: {settings.DATABASE_URL}. "
            "Jalankan database lalu: python -m onprem_ai db migrate"
        )
    acl.set_tier_map(repository.dokumen_tier())
    try:
        if args.transport == "stdio":
            mcp.run("stdio")
        else:
            mcp.run(args.transport, host=args.host, port=args.port)
    finally:
        # Lepaskan Qdrant lokal supaya direktori storage/qdrant tidak terkunci
        # setelah klien MCP keluar.
        store.tutup()


if __name__ == "__main__":
    main()
