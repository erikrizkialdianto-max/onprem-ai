"""Klien contoh untuk POST /ask/stream (SSE).

Mengukur time-to-first-token dan total waktu, lalu mencetak event yang diterima.

Contoh:
    python -m onprem_ai serve
    python scripts/stream_client.py "Apa saja kategori catatan kunjungan?"

Kredensial wajib dari environment (ONPREM_ADMIN_PASSWORD); tanpa itu skrip
berhenti dengan pesan jelas — tidak ada password bawaan.
"""

import json
import os
import sys
import time
import urllib.request

BASE = os.environ.get("ONPREM_BASE_URL", "http://127.0.0.1:8788")
EMAIL = os.environ.get("ONPREM_ADMIN_EMAIL", "admin@onprem.local")
PASSWORD = os.environ.get("ONPREM_ADMIN_PASSWORD", "")
if not PASSWORD:
    print("ONPREM_ADMIN_PASSWORD belum diatur di environment.", file=sys.stderr)
    sys.exit(2)


def login():
    req = urllib.request.Request(
        f"{BASE}/auth/login",
        data=json.dumps({"email": EMAIL, "password": PASSWORD}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["token"]


def alir(token, pertanyaan, mode="llm"):
    """Kirim request dan kembalikan statistik + event.

    Dibaca dengan read1(): iterasi baris menunggu buffer penuh, sehingga semua
    token terlihat datang sekaligus dan pengukuran TTFT jadi salah.
    """
    req = urllib.request.Request(
        f"{BASE}/ask/stream",
        data=json.dumps({"pertanyaan": pertanyaan, "mode": mode}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    mulai = time.perf_counter()
    ttft = None
    teks = []
    akhir = None
    event = None
    sisa = b""

    with urllib.request.urlopen(req, timeout=300) as r:
        while True:
            potong = r.read1(4096)
            if not potong:
                break
            sisa += potong
            while b"\n" in sisa:
                baris, sisa = sisa.split(b"\n", 1)
                baris = baris.decode("utf-8").rstrip("\r")
                if baris.startswith("event: "):
                    event = baris[7:]
                elif baris.startswith("data: "):
                    data = json.loads(baris[6:])
                    if event == "delta":
                        if ttft is None:
                            ttft = time.perf_counter() - mulai
                        teks.append(data["teks"])
                    elif event == "selesai":
                        akhir = data
    return {
        "ttft": ttft,
        "total": time.perf_counter() - mulai,
        "teks": "".join(teks),
        "akhir": akhir,
    }


def main(argv):
    pertanyaan = " ".join(argv) or "Apa saja kategori catatan kunjungan?"
    token = login()
    hasil = alir(token, pertanyaan)
    akhir = hasil["akhir"] or {}

    print(f"TANYA : {pertanyaan}")
    print(
        "TTFT  : "
        + (
            "belum ada delta"
            if hasil["ttft"] is None
            else f"{hasil['ttft'] * 1000:.0f} ms"
        )
    )
    print(f"TOTAL : {hasil['total'] * 1000:.0f} ms")
    print(f"STATUS: {'ditolak' if akhir.get('ditolak') else 'dijawab'}")
    if akhir.get("alasan"):
        print(f"ALASAN: {akhir['alasan']}")
    print(f"JAWAB : {akhir.get('jawaban') or hasil['teks']}")
    if akhir.get("sitasi"):
        print("SUMBER: " + ", ".join(s["sumber"] for s in akhir["sitasi"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
