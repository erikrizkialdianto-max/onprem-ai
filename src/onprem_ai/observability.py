"""
Observabilitas produksi ringan: logging JSON terstruktur, request-id,
dan metrik in-memory per proses (tanpa dependensi baru).

Metrik sengaja sederhana: hitungan per rute/status dan sampel latensi
ring buffer. Ini cukup untuk pilot on-prem satu proses; bukan pengganti
Prometheus/OpenTelemetry bila nanti multi-worker.
"""

import json
import logging
import statistics
import threading
import time
import uuid
from collections import deque
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
MULAI_PROSES = time.monotonic()

_lock = threading.Lock()
_total = 0
_per_status = {}
_per_rute = {}
_latensi = {}  # rute -> deque milidetik
_MAKS_SAMPEL = 500


class JsonFormatter(logging.Formatter):
    """Satu baris JSON per event; request_id ikut dari context var."""

    def format(self, record: logging.LogRecord) -> str:
        muatan = {
            "waktu": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "pesan": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        for kunci in (
            "rute",
            "status",
            "latensi_ms",
            "metode",
            "durasi_ms",
            "galat",
            "mode_llm",
        ):
            nilai = getattr(record, kunci, None)
            if nilai is not None:
                muatan[kunci] = nilai
        if record.exc_info:
            muatan["galat"] = self.formatException(record.exc_info)
        return json.dumps(muatan, ensure_ascii=False)


def pasang_logging() -> logging.Logger:
    """Pasang formatter JSON pada logger 'onprem' (idempoten).

    Dua tujuan: stderr (terlihat di console/launcher) DAN berkas rotasi
    storage/onprem.log yang selalu APPEND (tidak pernah ditimpa saat
    restart; rotasi 5 MB x 3 berkas lama).
    """
    logger = logging.getLogger("onprem")
    if not any(getattr(h, "_onprem_json", False) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        handler._onprem_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    if not any(getattr(h, "_onprem_file", False) for h in logger.handlers):
        from logging.handlers import RotatingFileHandler

        from onprem_ai import settings

        log_path = settings.STORAGE_DIR / "onprem.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(JsonFormatter())
        file_handler._onprem_file = True  # type: ignore[attr-defined]
        logger.addHandler(file_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def buat_request_id(dari_header: str | None = None) -> str:
    kandidat = (dari_header or "").strip()
    if kandidat and len(kandidat) <= 64:
        return kandidat
    return uuid.uuid4().hex[:16]


def catat_metrik(rute: str, status: int, latensi_ms: float) -> None:
    global _total
    with _lock:
        _total += 1
        kunci_status = str(status)
        _per_status[kunci_status] = _per_status.get(kunci_status, 0) + 1
        _per_rute[rute] = _per_rute.get(rute, 0) + 1
        sampel = _latensi.setdefault(rute, deque(maxlen=_MAKS_SAMPEL))
        sampel.append(latensi_ms)


def ringkasan_metrik() -> dict:
    """Snapshot metrik: total, per status/rute, latensi p50/p95 per rute."""
    with _lock:
        per_rute = {}
        for rute, sampel in _latensi.items():
            if not sampel:
                continue
            terurut = sorted(sampel)
            p95 = terurut[min(len(terurut) - 1, int(0.95 * len(terurut)))]
            per_rute[rute] = {
                "jumlah": _per_rute.get(rute, 0),
                "latensi_ms_p50": round(statistics.median(terurut), 1),
                "latensi_ms_p95": round(p95, 1),
            }
        return {
            "uptime_s": round(time.monotonic() - MULAI_PROSES, 1),
            "total_request": _total,
            "per_status": dict(_per_status),
            "per_rute": per_rute,
        }
