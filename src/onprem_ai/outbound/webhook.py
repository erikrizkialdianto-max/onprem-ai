"""Webhook keluar bertanda tangan HMAC, dengan allowlist dan tanpa redirect."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from onprem_ai import settings

POLA_EVENT = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
MAKS_BODY = 64 * 1024
MAKS_RESPONS = 2000


class WebhookDitolak(ValueError):
    """Konfigurasi/URL/payload tidak memenuhi kebijakan outbound."""


class WebhookGagal(RuntimeError):
    """Pengiriman sudah dicoba tetapi gagal (jaringan/HTTP non-2xx)."""


class _TanpaRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise WebhookGagal(f"redirect ditolak (HTTP {code})")


def _port_default(skema):
    return 443 if skema == "https" else 80


def _origin(url):
    p = urlparse(url)
    return (
        p.scheme.lower(),
        (p.hostname or "").lower(),
        p.port or _port_default(p.scheme),
    )


def _allowlist():
    hasil = []
    for entri in settings.OUTBOUND_WEBHOOK_ALLOWLIST.split(","):
        entri = entri.strip()
        if not entri:
            continue
        p = urlparse(entri)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise WebhookDitolak(
                f"entri OUTBOUND_WEBHOOK_ALLOWLIST tidak valid: {entri!r}"
            )
        hasil.append(_origin(entri))
    return hasil


def _loopback(host):
    if host in {"localhost", "::1"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _alamat_privat(host, port):
    """True bila hostname resolve ke alamat internal. Cegah SSRF/DNS rebinding."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebhookDitolak(f"host tidak bisa di-resolve: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return True
    return False


def validasi_url(url):
    """Validasi skema, origin allowlist, dan tujuan jaringan."""
    if not isinstance(url, str) or not url.strip():
        raise WebhookDitolak("url webhook wajib diisi.")
    url = url.strip()
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        raise WebhookDitolak("url webhook wajib memakai http/https.")
    if p.username or p.password:
        raise WebhookDitolak("url webhook tidak boleh memuat kredensial.")
    if p.fragment:
        raise WebhookDitolak("url webhook tidak boleh memuat fragment.")
    host = (p.hostname or "").lower()
    if not host:
        raise WebhookDitolak("url webhook tidak memuat host.")
    if p.scheme == "http" and not _loopback(host):
        raise WebhookDitolak("http hanya diizinkan untuk loopback; gunakan https.")

    allow = _allowlist()
    if not allow:
        raise WebhookDitolak(
            "OUTBOUND_WEBHOOK_ALLOWLIST belum diisi; webhook keluar dimatikan."
        )
    if _origin(url) not in allow:
        raise WebhookDitolak(f"origin webhook tidak ada di allowlist: {url}")

    if not _loopback(host) and _alamat_privat(host, p.port or _port_default(p.scheme)):
        raise WebhookDitolak("host webhook resolve ke alamat internal.")
    return url


def validasi_webhook(payload):
    """Validasi payload aksi kirim_webhook dan kembalikan bentuk normal."""
    if not isinstance(payload, dict):
        raise WebhookDitolak("payload webhook wajib berupa objek.")
    url = validasi_url(payload.get("url"))
    event = payload.get("event") or "lead.updated"
    if not isinstance(event, str) or not POLA_EVENT.match(event):
        raise WebhookDitolak(
            "event hanya boleh huruf, angka, titik, garis bawah, minus."
        )
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        raise WebhookDitolak("data webhook wajib berupa objek.")
    if len(settings.OUTBOUND_WEBHOOK_SECRET) < 16:
        raise WebhookDitolak(
            "OUTBOUND_WEBHOOK_SECRET belum diisi (minimal 16 karakter)."
        )
    body = _body(action_id=0, event=event, data=data)
    if len(body) > MAKS_BODY:
        raise WebhookDitolak(f"payload webhook melebihi {MAKS_BODY} byte.")
    return {"url": url, "event": event, "data": data}


def _body(*, action_id, event, data):
    return json.dumps(
        {"action_id": action_id, "event": event, "data": data},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def tanda_tangan(secret, timestamp, body):
    pesan = str(timestamp).encode("ascii") + b"." + body
    return hmac.new(secret.encode("utf-8"), pesan, hashlib.sha256).hexdigest()


def kirim_webhook(payload, *, action_id, secret=None, timeout=None):
    """Kirim POST bertanda tangan. Raise WebhookGagal bila gagal."""
    secret = secret or settings.OUTBOUND_WEBHOOK_SECRET
    if len(secret) < 16:
        raise WebhookDitolak(
            "OUTBOUND_WEBHOOK_SECRET belum diisi (minimal 16 karakter)."
        )
    url = validasi_url(payload.get("url"))
    event = payload.get("event") or "lead.updated"
    data = payload.get("data") or {}
    body = _body(action_id=action_id, event=event, data=data)
    if len(body) > MAKS_BODY:
        raise WebhookDitolak(f"payload webhook melebihi {MAKS_BODY} byte.")

    timestamp = int(time.time())
    signature = tanda_tangan(secret, timestamp, body)
    idempotency = f"aksi-{action_id}"
    req = Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "onprem-ai/outbound",
            "X-Onprem-Event": event,
            "X-Onprem-Timestamp": str(timestamp),
            "X-Onprem-Idempotency-Key": idempotency,
            "X-Onprem-Signature": f"sha256={signature}",
        },
    )
    batas = min(max(float(timeout or settings.OUTBOUND_TIMEOUT_SECONDS), 1.0), 30.0)
    opener = build_opener(_TanpaRedirect)
    try:
        with opener.open(req, timeout=batas) as resp:
            kode = resp.status
            teks = resp.read(MAKS_RESPONS).decode("utf-8", "replace")
    except HTTPError as exc:
        teks = exc.read(MAKS_RESPONS).decode("utf-8", "replace")
        raise WebhookGagal(f"HTTP {exc.code}: {teks}") from exc
    except URLError as exc:
        raise WebhookGagal(f"gagal menghubungi webhook: {exc.reason}") from exc
    except WebhookGagal:
        raise
    except Exception as exc:  # noqa: BLE001
        raise WebhookGagal(f"gagal mengirim webhook: {exc}") from exc

    if not 200 <= kode < 300:
        raise WebhookGagal(f"HTTP {kode}: {teks}")
    return {
        "status": kode,
        "response_body": teks,
        "signature": signature,
        "timestamp": timestamp,
        "idempotency_key": idempotency,
    }
