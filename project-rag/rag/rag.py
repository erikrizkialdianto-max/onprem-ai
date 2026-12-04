"""
RAG inti: hybrid retrieval (embedding + TF-IDF) + jawaban dengan sitasi.

Catatan jujur: versi ini BELUM memakai LLM. Jawaban diambil utuh dari chunk
dokumen teratas (retrieval-only baseline). Ini urutan yang benar: kalau
retrieval-nya salah, LLM tidak akan menolong.

Kenapa hybrid:
- Embedding  -> tahan parafrase ("dicatat" vs "catat", "melindungi" vs "menangani").
- TF-IDF     -> kuat pada istilah persis (kode fungsi, angka, nama produk).

Pengaman "tidak ditemukan":
1. SKOR_MIN         -> chunk teratas terlalu lemah.
2. MIN_COVERAGE_IDF -> kata khas pertanyaan tidak muncul sama sekali.
"""

import re
from pathlib import Path

import joblib
import numpy as np
from model2vec import StaticModel
from sklearn.metrics.pairwise import cosine_similarity

BASE = Path(__file__).resolve().parent.parent
STORE = BASE / "storage" / "index.joblib"

BOBOT_EMBEDDING = 0.55
BOBOT_TFIDF = 0.20
BOBOT_COVERAGE = 0.20
BOBOT_JUDUL = 0.05
SKOR_MIN = 0.22
MIN_COVERAGE = 0.25
MAKS_PANJANG_JAWABAN = 700

STOPWORD = {
    "apa", "apakah", "berapa", "bagaimana", "kapan", "siapa", "dimana",
    "mengapa", "kenapa", "adalah", "akan", "atau", "dengan", "dari", "dalam",
    "pada", "untuk", "yang", "ini", "itu", "juga", "bisa", "dapat", "harus",
    "saja", "tidak", "agar", "oleh", "secara", "cara", "jika", "bila",
    "perusahaan", "toko", "sistem", "data", "dan", "di", "ke", "the", "and",
    "for", "with", "per", "nya", "ada", "hal",
}

_cache = None
_model = None


def _muat():
    global _cache
    if _cache is None:
        if not STORE.exists():
            raise SystemExit("Index belum ada. Jalankan: python project-rag/rag/ingest.py")
        _cache = joblib.load(STORE)
    return _cache


def _muat_model():
    global _model
    if _model is None:
        _model = StaticModel.from_pretrained(_muat()["model_name"])
    return _model


def _kata(teks):
    """Ambil kata penting. Batas panjang 2 supaya 'MFA', 'API', 'VPN' ikut."""
    return {
        w for w in re.findall(r"\w+", teks.lower())
        if len(w) >= 2 and w not in STOPWORD
    }


def _bobot_kata(d):
    """Bobot IDF per kata: kata langka lebih penting daripada kata umum."""
    vec = d["vectorizer"]
    kosakata = vec.vocabulary_
    idf = vec.idf_
    tipikal = float(idf.mean()) if len(idf) else 1.0

    def bobot(kata):
        i = kosakata.get(kata)
        return float(idf[i]) if i is not None else tipikal

    return bobot


def retrieve(pertanyaan, k=4):
    """Hybrid retrieval: 70% kemiripan embedding + 30% kemiripan TF-IDF."""
    d = _muat()
    model = _muat_model()

    vektor = np.asarray(model.encode([pertanyaan]), dtype="float32")[0]
    vektor /= np.linalg.norm(vektor) + 1e-9
    sim_embedding = d["embeddings"] @ vektor

    q = d["vectorizer"].transform([pertanyaan])
    sim_tfidf = cosine_similarity(q, d["matrix"])[0]

    istilah = _kata(pertanyaan)
    bobot = _bobot_kata(d)
    total_bobot = sum(bobot(w) for w in istilah) or 1.0

    kandidat = []
    for i, chunk in enumerate(d["chunks"]):
        kata_isi = _kata(chunk["heading"] + " " + chunk["text"])
        cocok = istilah & kata_isi
        bobot_cocok = sum(bobot(w) for w in cocok)
        coverage = bobot_cocok / total_bobot

        kata_judul = _kata(chunk["heading"])
        judul_hit = len(istilah & kata_judul) / len(istilah) if istilah else 0.0

        skor = (
            BOBOT_EMBEDDING * float(sim_embedding[i])
            + BOBOT_TFIDF * float(sim_tfidf[i])
            + BOBOT_COVERAGE * coverage
            + BOBOT_JUDUL * judul_hit
        )
        kandidat.append({
            "chunk": chunk,
            "skor": skor,
            "skor_embedding": float(sim_embedding[i]),
            "overlap": len(cocok),
            "coverage": coverage,
        })

    kandidat.sort(key=lambda x: x["skor"], reverse=True)
    return kandidat[:k]


def _bersih(teks):
    t = re.sub(r"#+\s*", "", teks)
    t = re.sub(r"^[>*\-\s]+|^\d+[.)]\s+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _potong(teks, maks):
    if len(teks) <= maks:
        return teks
    potong = teks[:maks]
    sp = potong.rfind(" ")
    return (potong[:sp] if sp > 0 else potong).rstrip() + " ..."


def _tidak_ditemukan():
    return {
        "ok": True,
        "jawaban": "Maaf, informasi tersebut tidak ditemukan di dokumen yang tersedia.",
        "sitasi": [],
        "skor_teratas": 0.0,
        "konteks": [],
    }


def jawab(pertanyaan, k=4):
    """Ambil chunk teratas dan kembalikan sebagai jawaban bersitasi."""
    hasil = retrieve(pertanyaan, k)

    if (
        not hasil
        or hasil[0]["skor"] < SKOR_MIN
        or (hasil[0]["overlap"] == 0 and hasil[0]["coverage"] < MIN_COVERAGE)
    ):
        return _tidak_ditemukan()

    ambang = max(SKOR_MIN, hasil[0]["skor"] * 0.92)
    relevan = [h for h in hasil if h["skor"] >= ambang][:2]

    teratas = relevan[0]["chunk"]
    judul = teratas.get("heading") or ""
    isi = _potong(_bersih(teratas["text"]), MAKS_PANJANG_JAWABAN)
    jawaban = f"{judul}: {isi}" if judul and judul != "Umum" else isi

    sitasi, terlihat = [], set()
    for h in relevan:
        sumber = h["chunk"]["source"]
        if sumber in terlihat:
            continue
        terlihat.add(sumber)
        sitasi.append({
            "sumber": sumber,
            "bagian": h["chunk"]["heading"],
            "chunk": h["chunk"]["id"],
            "skor": round(h["skor"], 3),
        })

    return {
        "ok": True,
        "jawaban": jawaban,
        "sitasi": sitasi,
        "skor_teratas": round(hasil[0]["skor"], 3),
        "konteks": [h["chunk"] for h in relevan],
    }
