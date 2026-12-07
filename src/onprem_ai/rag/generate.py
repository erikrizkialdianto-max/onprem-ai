"""
Generator LLM lokal (Ollama) di atas hasil retrieval.

Tiga langkah, dipisah supaya model 1.5B tidak kebingungan:

1. RETRIEVAL   -> ambil chunk relevan (embedding + TF-IDF).
2. KELAYAKAN   -> model menjawab biner: apakah konteks memuat jawabannya?
                  Ini yang menolak pertanyaan di luar dokumen.
3. JAWABAN     -> model menulis jawaban ringkas. Sitasi TIDAK diminta ke model,
                  tapi diambil dari metadata retrieval (lebih andal).

Jalankan demo:  python scripts/rag/generate.py
"""

import json
import re
import time
import urllib.error
import urllib.request

from onprem_ai import settings
from onprem_ai.rag import acl
from onprem_ai.rag.retrieval import _tidak_ditemukan, retrieve

OLLAMA_URL = settings.OLLAMA_URL
MODEL = settings.RAG_MODEL

SKOR_MIN = 0.22
MAKS_KONTEKS = 4
MAKS_SITASI = 2

PROMPT_LAYAK = """Apakah PERTANYAAN membahas topik yang juga dibahas KONTEKS?

KONTEKS:
{konteks}

PERTANYAAN: {pertanyaan}"""

SKEMA_LAYAK = {
    "type": "object",
    "properties": {"topik_sama": {"type": "boolean"}},
    "required": ["topik_sama"],
}

PROMPT_JAWAB = """Jawab pertanyaan berdasarkan konteks di bawah. Gunakan Bahasa Indonesia,
1 sampai 3 kalimat, tanpa daftar bernomor. Jangan menambah informasi dari luar konteks.

KONTEKS:
{konteks}

PERTANYAAN: {pertanyaan}

JAWABAN:"""


def _panggil_ollama(prompt, timeout=300, num_predict=200, skema=None):
    muatan = {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0,
            "num_predict": num_predict,
            "num_ctx": 2048,
            "repeat_penalty": 1.15,
        },
    }
    if skema is not None:
        muatan["format"] = skema
    body = json.dumps(muatan).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise SystemExit(f"Tidak bisa menghubungi Ollama di {OLLAMA_URL}: {e}") from e


def _layak(pertanyaan, konteks):
    """Apakah pertanyaan masih berada di topik dokumen? Output dipaksa JSON."""
    data = _panggil_ollama(
        PROMPT_LAYAK.format(konteks=konteks, pertanyaan=pertanyaan),
        num_predict=40,
        skema=SKEMA_LAYAK,
    )
    teks = (data.get("response") or "").strip()
    try:
        return bool(json.loads(teks).get("topik_sama"))
    except (json.JSONDecodeError, AttributeError):
        return False


def _susun_konteks(hasil):
    baris = []
    for i, h in enumerate(hasil, 1):
        c = h["chunk"]
        baris.append(f"[{i}] ({c['source']} - {c['heading']})\n{c['text']}")
    return "\n\n".join(baris)


def _rapikan(teks, maks_kalimat=3):
    """Buang Markdown, kalimat duplikat, dan batasi panjang.

    Model kecil sering mengulang kalimat yang sama sampai kehabisan token.
    Deduplikasi di sini lebih andal daripada menaikkan repeat_penalty saja.
    """
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", teks)
    t = re.sub(r"^\s*[-*]\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*\d+[.)]\s+", "", t, flags=re.M)
    t = re.sub(r"\s+", " ", t).strip()

    kalimat, terlihat = [], set()
    for k in re.split(r"(?<=[.!?])\s+", t):
        k = k.strip()
        if not k:
            continue
        kunci = re.sub(r"[^a-z0-9 ]", "", k.lower())
        if kunci in terlihat:
            continue
        terlihat.add(kunci)
        kalimat.append(k)
        if len(kalimat) >= maks_kalimat:
            break
    return " ".join(kalimat)


def _tolak(mulai):
    keluaran = _tidak_ditemukan()
    keluaran["mode"] = "llm"
    keluaran["detik"] = round(time.perf_counter() - mulai, 1)
    return keluaran


def jawab_llm(pertanyaan, k=MAKS_KONTEKS, user_tier=None):
    """Retrieval + cek kelayakan + jawaban LLM + sitasi dari metadata.

    user_tier="public" membatasi konteks ke dokumen publik SEBELUM model
    dipanggil, jadi dokumen restricted tidak pernah menjadi bagian prompt.
    """
    mulai = time.perf_counter()
    hasil = retrieve(pertanyaan, k, user_tier)

    if not hasil or hasil[0]["skor"] < SKOR_MIN:
        return _tolak(mulai)

    konteks = _susun_konteks(hasil)

    if not _layak(pertanyaan, konteks):
        return _tolak(mulai)

    data = _panggil_ollama(
        PROMPT_JAWAB.format(konteks=konteks, pertanyaan=pertanyaan),
        num_predict=160,
    )
    teks = _rapikan(data.get("response") or "")
    if not teks:
        return _tolak(mulai)

    sitasi, terlihat = [], set()
    for h in hasil:
        if h["skor"] < SKOR_MIN:
            break  # hasil sudah terurut; sisanya juga di bawah ambang
        sumber = h["chunk"]["source"]
        if sumber in terlihat:
            continue
        terlihat.add(sumber)
        sitasi.append(
            {
                "sumber": sumber,
                "bagian": h["chunk"]["heading"],
                "chunk": h["chunk"]["id"],
                "tier": acl.tier_dokumen(sumber),
                "skor": round(h["skor"], 3),
            }
        )
        if len(sitasi) >= MAKS_SITASI:
            break

    return {
        "ok": True,
        "mode": "llm",
        "jawaban": teks,
        "sitasi": sitasi,
        "skor_teratas": round(hasil[0]["skor"], 3),
        "detik": round(time.perf_counter() - mulai, 1),
        "token": {
            "prompt": data.get("prompt_eval_count") or 0,
            "output": data.get("eval_count") or 0,
        },
    }


if __name__ == "__main__":
    contoh = [
        "Bagaimana cara melindungi token API?",
        "Apa saja kategori catatan kunjungan?",
        "Berapa gaji CEO perusahaan?",
    ]
    for t in contoh:
        h = jawab_llm(t)
        print("=" * 78)
        print("TANYA :", t)
        print("JAWAB :", h["jawaban"])
        print("SUMBER:", [s["sumber"] for s in h["sitasi"]])
        print(f"SKOR  : {h['skor_teratas']} | {h['detik']} detik")
        print()
