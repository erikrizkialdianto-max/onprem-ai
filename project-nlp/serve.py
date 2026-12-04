"""
Endpoint prediksi sederhana (tanpa framework) — untuk membuktikan model bisa
dipanggil lewat HTTP oleh dashboard.

Jalankan:  python project-nlp/serve.py
Uji:       POST http://localhost:8787/predict  {"teks": "..."}
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import joblib

MODEL = Path(__file__).parent / "models" / "model_nlp.joblib"
model = joblib.load(MODEL)
kelas = model.named_steps["klasifikasi"].classes_

PORT = 8787


class Handler(BaseHTTPRequestHandler):
    def _kirim(self, kode, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(kode)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.end_headers()

    def do_GET(self):
        if self.path == "/health":
            self._kirim(200, {"ok": True, "model": "nlp-kunjungan", "kelas": list(kelas)})
        else:
            self._kirim(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/predict":
            self._kirim(404, {"ok": False, "error": "not found"})
            return
        panjang = int(self.headers.get("Content-Length") or 0)
        mentah = self.rfile.read(panjang).decode("utf-8") if panjang else ""
        try:
            data = json.loads(mentah)
        except json.JSONDecodeError:
            self._kirim(400, {"ok": False, "error": "JSON tidak valid"})
            return

        teks = str(data.get("teks") or "").strip()
        if not teks:
            self._kirim(400, {"ok": False, "error": "field 'teks' wajib diisi"})
            return

        prob = model.predict_proba([teks])[0]
        urut = prob.argsort()[::-1]
        self._kirim(200, {
            "ok": True,
            "teks": teks,
            "label": kelas[urut[0]],
            "probabilitas": {
                kelas[i]: round(float(prob[i]), 4) for i in urut
            },
        })

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Server prediksi jalan di http://localhost:{PORT}")
    print("  GET  /health")
    print("  POST /predict  {\"teks\": \"...\"}")
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
