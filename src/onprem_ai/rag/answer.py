"""
Jalur jawaban produksi: penjaga input -> Qdrant (filter tier) -> sitasi -> audit.

Fungsi ini yang dipakai endpoint /ask. Skrip evaluasi kualitas memanggil
`retrieval.jawab()` langsung supaya angka retrieval tidak bercampur dengan
kebijakan akses.
"""

import time

from onprem_ai import audit
from onprem_ai.rag import acl, answerability, store
from onprem_ai.rag.retrieval import jawab

PESAN_KOSONG = "Maaf, informasi tersebut tidak ditemukan di dokumen yang tersedia."


def _hasil(tier, *, answer, citations, score, blocked=None, latency_ms=0):
    return {
        "ok": blocked is None,
        "ditolak": blocked is not None,
        "alasan": blocked,
        "jawaban": answer,
        "sitasi": citations,
        "skor_teratas": score,
        "user_tier": tier,
        "backend": "qdrant",
        "diredaksi": 0,
        "latency_ms": latency_ms,
    }


def ask(
    pertanyaan,
    user_tier=acl.PUBLIC,
    k=4,
    *,
    pengguna=None,
    tenant_id=acl.DEFAULT_TENANT,
    channel="api",
    catat_audit=True,
):
    """
    Jawab satu pertanyaan dengan ACL ketat.

    user_tier default "public" (fail-closed). Tier berasal dari role user yang
    sudah diautentikasi, bukan dari body request. tenant_id berasal dari akun,
    bukan dari header/body, dan memfilter dokumen + payload Qdrant.
    """
    mulai = time.perf_counter()
    tier = acl.validasi_tier(user_tier)
    acl.validasi_tenant(tenant_id)
    pertanyaan = (pertanyaan or "").strip()
    email = (pengguna or {}).get("email")
    role = (pengguna or {}).get("role")

    def selesai(hasil, outcome, reason=None):
        hasil["latency_ms"] = int((time.perf_counter() - mulai) * 1000)
        # E.16: Redaksi pertanyaan sebelum dicatat ke audit, supaya token/kredensial
        # yang disematkan pengguna tidak menyimpel ke log/ tabel audit.
        pertanyaan_terdaksi, _ = acl.redaksi(pertanyaan)
        if catat_audit:
            audit.catat(
                question=pertanyaan_terdaksi,
                outcome=outcome,
                user_email=email,
                role=role,
                reason=reason,
                sources=[s["sumber"] for s in hasil["sitasi"]],
                top_score=hasil["skor_teratas"] or None,
                latency_ms=hasil["latency_ms"],
                channel=channel,
                tenant_id=tenant_id,
            )
        return hasil

    alasan = acl.periksa_input(pertanyaan)
    if alasan:
        return selesai(
            _hasil(
                tier, answer=acl.PESAN_TOLAK, citations=[], score=0.0, blocked=alasan
            ),
            "blocked",
            alasan,
        )

    try:
        hasil = jawab(
            pertanyaan,
            k=k,
            backend="qdrant",
            user_tier=tier,
            veto=acl.veto_akhir,
            tenant_id=tenant_id,
        )
    except RuntimeError as exc:
        # Infrastruktur belum siap: jangan menyamar sebagai "tidak ditemukan".
        raise RuntimeError(str(exc)) from exc

    konteks = hasil.pop("konteks", []) or []
    alasan_sitasi = answerability.verifikasi_sitasi(hasil["jawaban"], konteks)
    if alasan_sitasi and hasil["sitasi"]:
        ditolak = _hasil(
            tier,
            answer=acl.PESAN_TOLAK,
            citations=[],
            score=hasil["skor_teratas"],
            blocked=alasan_sitasi,
        )
        return selesai(ditolak, "not_found", alasan_sitasi)

    # Pertahanan berlapis: sitasi di luar tier adalah bug kebijakan, bukan
    # sesuatu yang boleh diteruskan.
    boleh = set(acl.tier_terlihat(tier))
    luar = [s["sumber"] for s in hasil["sitasi"] if s.get("tier") not in boleh]
    if luar:
        raise RuntimeError(f"kebocoran tier terdeteksi: {luar}")

    teks, disensor = acl.redaksi(hasil["jawaban"])
    hasil["jawaban"] = teks
    # Tidak ada sitasi = sistem menolak menjawab, termasuk saat ACL menyaring
    # seluruh dokumen. Jangan laporkan "dijawab" hanya karena request sukses.
    hasil["ditolak"] = not bool(hasil["sitasi"])
    hasil["diredaksi"] = disensor
    hasil["latency_ms"] = 0

    outcome = "answered" if hasil["sitasi"] else "not_found"
    alasan_kosong = None if hasil["sitasi"] else hasil.get("alasan")
    return selesai(hasil, outcome, alasan_kosong)


def siap():
    """Cek cepat: koleksi Qdrant bisa dibuka. Dipakai /health."""
    try:
        store.klien()
        return True
    except Exception:
        return False
