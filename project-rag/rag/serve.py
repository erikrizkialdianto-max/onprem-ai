"""
Endpoint RAG sederhana (tanpa framework).

Jalankan:  python project-rag/rag/serve.py
Uji:       POST http://localhost:8788/ask  {"pertanyaan": "...", "mode": "llm"}

mode    : "ekstraktif" (default, cepat) atau "llm" (Ollama, lebih lambat).
backend : "numpy" (default) atau "qdrant" (vector store, mendukung filter).
izin    : ["produk.md"] -> hanya dokumen itu yang boleh dipakai (butuh qdrant).
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rag import jawab  # noqa: E402

PORT = 8788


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
            self._kirim(200, {
                "ok": True,
                "layanan": "rag-lokal",
                "mode": ["ekstraktif", "llm"],
                "backend": ["numpy", "qdrant"],
            })
        else:
            self._kirim(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/ask":
            self._kirim(404, {"ok": False, "error": "not found"})
            return
        panjang = int(self.headers.get("Content-Length") or 0)
        mentah = self.rfile.read(panjang).decode("utf-8") if panjang else ""
        try:
            data = json.loads(mentah)
        except json.JSONDecodeError:
            self._kirim(400, {"ok": False, "error": "JSON tidak valid"})
            return

        pertanyaan = str(data.get("pertanyaan") or "").strip()
        if not pertanyaan:
            self._kirim(400, {"ok": False, "error": "field 'pertanyaan' wajib diisi"})
            return

        mode = str(data.get("mode") or "ekstraktif").lower()
        backend = str(data.get("backend") or "numpy").lower()
        izin = data.get("sumber_diizinkan")

        if izin is not None:
            if not isinstance(izin, list) or not all(isinstance(x, str) for x in izin):
                self._kirim(400, {
                    "ok": False,
                    "error": "'sumber_diizinkan' harus berupa list nama dokumen",
                })
                return
            if mode == "llm":
                # Jangan diam-diam mengabaikan filter: itu kebocoran data.
                self._kirim(400, {
                    "ok": False,
                    "error": "filter 'sumber_diizinkan' belum didukung mode llm",
                })
                return
            backend = "qdrant"

        if mode == "llm":
            from generate import jawab_llm
            hasil = jawab_llm(pertanyaan, k=int(data.get("k") or 4))
        else:
            hasil = jawab(
                pertanyaan,
                k=int(data.get("k") or 4),
                backend=backend,
                sumber_diizinkan=izin,
            )
            hasil.pop("konteks", None)  # jangan bocorkan seluruh konteks
        self._kirim(200, hasil)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"RAG server jalan di http://localhost:{PORT}")
    print("  GET  /health")
    print("  POST /ask  {\"pertanyaan\": \"...\"}")
    print("  POST /ask  {\"pertanyaan\": \"...\", \"backend\": \"qdrant\"}")
    print("  POST /ask  {\"pertanyaan\": \"...\", \"sumber_diizinkan\": [\"produk.md\"]}")
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
