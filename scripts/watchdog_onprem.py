"""
Watchdog server OnPrem: health-check berkala + auto-restart bila mati.

Tanpa dependensi tambahan. Log server ditulis APPEND ke
storage/onprem-server.log (tidak pernah ditimpa restart).

Jalankan terus-menerus (Task Scheduler / autostart):
  python scripts/watchdog_onprem.py [--interval 15] [--port 8788]
Hentikan dengan Ctrl+C — server yang ia mulai ikut dihentikan bersih.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cek_health(url: str, timeout: float = 5.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001 — semua kegagalan = belum sehat
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--interval", type=float, default=15.0)
    parser.add_argument("--gagal-maks", type=int, default=2)
    args = parser.parse_args()
    health_url = f"http://127.0.0.1:{args.port}/health"
    log_path = ROOT / "storage" / "onprem-server.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    anak = None
    gagal = 0
    print(json.dumps({"event": "watchdog mulai", "health": health_url}), flush=True)
    try:
        while True:
            if cek_health(health_url):
                gagal = 0
            else:
                gagal += 1
                print(
                    json.dumps({"event": "health gagal", "berturut": gagal}), flush=True
                )
                if gagal >= args.gagal_maks and (
                    anak is None or anak.poll() is not None
                ):
                    # PYTHONPATH hanya src repo. Dependensi WAJIB dari venv
                    # khusus service (ProgramData\OnPrem\venv) — JANGAN
                    # tambahkan site-packages per-user di sini: folder yang
                    # bisa ditulis akun biasa = eskalasi ke akun service.
                    # TEMP/HF_HOME ke storage repo: akun service tidak punya
                    # profil user yang bisa ditulis (penyebab task keluar
                    # cepat saat dijalankan sebagai OnPremSvc).
                    tmp_watchdog = ROOT / "storage" / "watchdog-tmp"
                    tmp_watchdog.mkdir(parents=True, exist_ok=True)
                    env_anak = {
                        **os.environ,
                        "PYTHONPATH": str(ROOT / "src"),
                        "TEMP": str(tmp_watchdog),
                        "TMP": str(tmp_watchdog),
                        "HF_HOME": str(tmp_watchdog / "hf-cache"),
                    }
                    with open(log_path, "ab") as berkas_log:
                        anak = subprocess.Popen(
                            [sys.executable, "-m", "onprem_ai", "serve"],
                            cwd=str(ROOT),
                            stdout=berkas_log,
                            stderr=berkas_log,
                            env=env_anak,
                        )
                    print(
                        json.dumps({"event": "server dimulai ulang", "pid": anak.pid}),
                        flush=True,
                    )
                    gagal = 0
                    time.sleep(10)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print(json.dumps({"event": "watchdog berhenti"}), flush=True)
        if anak is not None and anak.poll() is None:
            anak.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
