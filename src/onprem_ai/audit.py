"""Catat akses: PostgreSQL kalau tersedia, file JSONL sebagai fallback lokal."""

import json
import sys
from datetime import UTC, datetime

from onprem_ai import settings

_peringatan_ditampilkan = False

DEFAULT_TENANT = "default"


def catat(
    *,
    question,
    outcome,
    user_email=None,
    role=None,
    reason=None,
    sources=None,
    top_score=None,
    latency_ms=None,
    channel="api",
    tenant_id=DEFAULT_TENANT,
):
    """Tidak pernah menggagalkan jawaban: audit adalah efek samping."""
    global _peringatan_ditampilkan

    if settings.DATABASE_URL:
        try:
            from onprem_ai.db import repository

            repository.catat_audit(
                question,
                outcome,
                user_email=user_email,
                role=role,
                reason=reason,
                sources=sources,
                top_score=top_score,
                latency_ms=latency_ms,
                channel=channel,
                tenant_id=tenant_id,
            )
            return "postgres"
        except Exception as exc:  # noqa: BLE001
            if not _peringatan_ditampilkan:
                print(
                    f"[audit] PostgreSQL gagal ({exc}); memakai file lokal.",
                    file=sys.stderr,
                )
                _peringatan_ditampilkan = True

    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    entri = {
        "waktu": datetime.now(UTC).isoformat(timespec="seconds"),
        "pengguna": user_email,
        "role": role,
        "pertanyaan": (question or "")[:2000],
        "hasil": outcome,
        "alasan": reason,
        "sumber": list(sources or []),
        "skor": top_score,
        "ms": latency_ms,
        "kanal": channel,
        "tenant": tenant_id,
    }
    with settings.AUDIT_FALLBACK.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entri, ensure_ascii=False) + "\n")
    return "file"
