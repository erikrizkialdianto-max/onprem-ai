"""
Retrieval untuk produksi: Qdrant + ACL + penjaga input.

Bedanya dengan `rag.jawab()` (baseline numpy):
- vektor diambil dari koleksi `sop_docs` (Qdrant)
- user_tier wajib: "public" hanya melihat access_tier=public, "restricted" melihat
  keduanya — difilter di dalam query, bukan sesudah
- input diperiksa dulu (prompt injection / dump massal / permintaan rahasia)
- jawaban disensor dari pola kredensial
- setiap permintaan dicatat ke storage/audit.jsonl (lokal, di-gitignore)

Tetap ekstraktif: tidak ada LLM, tidak ada API eksternal.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "rag"))

import acl  # noqa: E402
import vektor  # noqa: E402
from rag import SKOR_MIN, jawab  # noqa: E402

AUDIT = BASE / "storage" / "audit.jsonl"


def _catat(entri):
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entri, ensure_ascii=False) + "\n")


def ask(pertanyaan, user_tier=acl.PUBLIC, k=4, audit=True):
    """
    Jawab satu pertanyaan dengan ACL ketat.

    user_tier default "public" (fail-closed): pemanggil harus sadar meminta
    akses lebih tinggi, bukan mendapatkannya karena lupa mengisi.
    """
    tier = acl.validasi_tier(user_tier)
    pertanyaan = (pertanyaan or "").strip()

    alasan = acl.periksa_input(pertanyaan)
    if alasan:
        hasil = {
            "ok": False,
            "ditolak": True,
            "alasan": alasan,
            "jawaban": acl.PESAN_TOLAK,
            "sitasi": [],
            "skor_teratas": 0.0,
            "user_tier": tier,
            "backend": "qdrant",
            "diredaksi": 0,
        }
        if audit:
            _catat({
                "waktu": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "tier": tier,
                "pertanyaan": pertanyaan[:200],
                "ditolak": alasan,
                "sitasi": [],
            })
        return hasil

    h = jawab(pertanyaan, k=k, backend="qdrant", user_tier=tier)
    h.pop("konteks", None)

    # Pertahanan berlapis: kalau ada sitasi di luar tier, itu bug kebijakan.
    boleh = set(acl.tier_terlihat(tier))
    luar = [s["sumber"] for s in h["sitasi"] if s.get("tier") not in boleh]
    if luar:
        raise RuntimeError(f"kebocoran tier terdeteksi: {luar}")

    teks, disensor = acl.redaksi(h["jawaban"])
    h["jawaban"] = teks
    h["ditolak"] = False
    h["backend"] = "qdrant"
    h["diredaksi"] = disensor

    if audit:
        _catat({
            "waktu": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tier": tier,
            "pertanyaan": pertanyaan[:200],
            "ditolak": None,
            "sitasi": [s["sumber"] for s in h["sitasi"]],
            "skor_teratas": h["skor_teratas"],
            "diredaksi": disensor,
        })
    return h


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Pakai: python project-rag/rag/ask_qdrant.py \"pertanyaan\" [public|restricted]")
        raise SystemExit(2)

    tanya = " ".join(sys.argv[1:-1]) if len(sys.argv) > 2 else sys.argv[1]
    tier_minta = sys.argv[-1] if len(sys.argv) > 2 else acl.PUBLIC
    if tier_minta not in acl.TIER_SAH:
        tanya = " ".join(sys.argv[1:])
        tier_minta = acl.PUBLIC

    try:
        vektor.bangun()
        hasil = ask(tanya, user_tier=tier_minta)
        print(json.dumps(hasil, ensure_ascii=False, indent=2))
    finally:
        vektor.tutup()
