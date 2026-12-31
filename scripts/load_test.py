"""
Uji beban sederhana untuk /ask mode ekstraktif (stdlib saja).

Server harus sudah jalan dan kredensial admin dari environment
(ONPREM_ADMIN_EMAIL / ONPREM_ADMIN_PASSWORD) — sama seperti smoke_api.py.
Ini alat ukur kasar untuk pilot satu proses, bukan benchmark resmi:
laporkan selalu bersama jumlah request dan konkurensinya.

  python scripts/load_test.py --total 20 --concurrency 4
  python scripts/load_test.py --total 8 --concurrency 1 --mode llm
"""

import argparse
import json
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = os.environ.get("ONPREM_API", "http://127.0.0.1:8788").rstrip("/")
PERTANYAAN = "Berapa persen retur maksimal agar produk baru lolos uji?"

_hasil = []
_kunci = threading.Lock()


def _login():
    email = os.environ.get("ONPREM_ADMIN_EMAIL") or "admin@onprem.local"
    password = os.environ.get("ONPREM_ADMIN_PASSWORD", "")
    if not password:
        print("ONPREM_ADMIN_PASSWORD belum diatur di environment.", file=sys.stderr)
        sys.exit(2)
    req = urllib.request.Request(
        f"{BASE}/auth/login",
        data=json.dumps({"email": email, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["token"]


def _satu(token, mode):
    req = urllib.request.Request(
        f"{BASE}/ask",
        data=json.dumps({"pertanyaan": PERTANYAAN, "mode": mode}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    mulai = time.perf_counter()
    status = 0
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        status = e.code
    except Exception:  # noqa: BLE001 — dihitung sebagai gagal di ringkasan
        status = 0
    with _kunci:
        _hasil.append(((time.perf_counter() - mulai) * 1000, status))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--total", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--mode", choices=("ekstraktif", "llm"), default="ekstraktif")
    args = parser.parse_args()

    token = _login()
    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        list(ex.map(lambda _: _satu(token, args.mode), range(args.total)))

    latensi = sorted(ms for ms, _ in _hasil)
    gagal = sum(1 for _, s in _hasil if s != 200)
    p95 = latensi[min(len(latensi) - 1, int(0.95 * len(latensi)))] if latensi else 0
    print(
        f"mode={args.mode} total={args.total} konkurensi={args.concurrency} "
        f"gagal={gagal} p50={statistics.median(latensi):.0f}ms "
        f"p95={p95:.0f}ms maks={latensi[-1]:.0f}ms"
    )
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(main())
