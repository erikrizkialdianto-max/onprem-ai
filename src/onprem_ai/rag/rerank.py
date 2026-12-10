"""
Reranker (learning-to-rank) tanpa PyTorch.

Baseline hybrid di rag.py menjumlahkan empat sinyal dengan bobot TETAP:
    0.55*embedding + 0.20*TF-IDF + 0.20*coverage + 0.05*judul
Bobot itu dipilih manual. Di sini bobotnya *dipelajari* dari data:
LogisticRegression pada fitur pasangan (pertanyaan, chunk).

Dua kegunaan:
1. RERANK     -> urutkan ulang kandidat dari retrieval hybrid.
2. GERBANG    -> probabilitas chunk teratas dipakai untuk menolak pertanyaan
                 yang tidak terjawab dokumen (pengganti aturan coverage).

Model dilatih oleh train_reranker.py, disimpan di storage/reranker.joblib.
Kalau model belum ada, modul ini tetap bisa dipakai (fitur saja).
"""

import re

import joblib
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from onprem_ai import settings
from onprem_ai.rag import retrieval as rag
from onprem_ai.rag.acl import TANPA_ACL_EVAL

MODEL_RERANK = settings.MODEL_RERANK_PATH

NAMA_FITUR = [
    "sim_embedding",
    "sim_tfidf",
    "coverage_idf",
    "judul_hit",
    "overlap_ratio",
    "bigram_ratio",
    "lcs_ratio",
    "idf_hilang_maks",
    "panjang_chunk",
    "skor_hybrid",
    "selisih_skor",
    "peringkat_inv",
]

_cache_model = None


def _peta(d):
    return {c["id"]: i for i, c in enumerate(d["chunks"])}


def _bigram(kata):
    return {(a, b) for a, b in zip(kata, kata[1:])}


def _urut(teks):
    """Token penting DALAM URUTAN (untuk bigram & LCS)."""
    return [
        w
        for w in re.findall(r"\w+", teks.lower())
        if len(w) >= 2 and w not in rag.STOPWORD
    ]


def _lcs_rasio(kata_q, kata_c):
    """Panjang runtutan kata berurutan terpanjang / jumlah kata pertanyaan."""
    if not kata_q or not kata_c:
        return 0.0
    q, c = list(kata_q), list(kata_c)
    terbaik = 0
    for i in range(len(q)):
        for j in range(len(c)):
            n = 0
            while i + n < len(q) and j + n < len(c) and q[i + n] == c[j + n]:
                n += 1
            terbaik = max(terbaik, n)
    return terbaik / len(q)


def _konteks(pertanyaan, d):
    """Hitung vektor query sekali, dipakai untuk semua kandidat."""
    model = rag._muat_model()
    v = np.asarray(model.encode([pertanyaan]), dtype="float32")[0]
    v /= np.linalg.norm(v) + 1e-9

    sim_emb = d["embeddings"] @ v
    q_tfidf = d["vectorizer"].transform([pertanyaan])
    sim_tfidf = cosine_similarity(q_tfidf, d["matrix"])[0]

    istilah = rag._kata(pertanyaan)
    bobot = rag._bobot_kata(d)
    total = sum(bobot(w) for w in istilah) or 1.0
    idf_maks = float(np.max(d["vectorizer"].idf_)) if len(d["vectorizer"].idf_) else 1.0

    return {
        "sim_emb": sim_emb,
        "sim_tfidf": sim_tfidf,
        "istilah": istilah,
        "bobot": bobot,
        "total_bobot": total,
        "idf_maks": idf_maks or 1.0,
    }


def fitur_satu(pertanyaan, chunk, ctx, idx, skor_hybrid, skor_top, peringkat):
    """Satu baris fitur untuk pasangan (pertanyaan, chunk)."""
    kata_q = rag._kata(pertanyaan)
    urut_q = _urut(pertanyaan)
    teks = chunk["heading"] + " " + chunk["text"]
    kata_c = rag._kata(teks)
    urut_c = _urut(teks)

    cocok = kata_q & kata_c
    bobot = ctx["bobot"]
    coverage = sum(bobot(w) for w in cocok) / ctx["total_bobot"]

    hilang = kata_q - kata_c
    idf_hilang = max((bobot(w) for w in hilang), default=0.0)

    kata_judul = rag._kata(chunk["heading"])
    judul_hit = len(kata_q & kata_judul) / len(kata_q) if kata_q else 0.0

    bg_q, bg_c = _bigram(urut_q), _bigram(urut_c)
    bigram_ratio = len(bg_q & bg_c) / len(bg_q) if bg_q else 0.0

    return [
        float(ctx["sim_emb"][idx]),
        float(ctx["sim_tfidf"][idx]),
        coverage,
        judul_hit,
        len(cocok) / len(kata_q) if kata_q else 0.0,
        bigram_ratio,
        _lcs_rasio(urut_q, urut_c),
        idf_hilang / ctx["idf_maks"],
        min(len(chunk["text"]) / 700.0, 1.5),
        float(skor_hybrid),
        float(skor_hybrid - skor_top),
        1.0 / peringkat,
    ]


def matriks_fitur(pertanyaan, kandidat, d=None, peta=None):
    """Matriks fitur untuk daftar kandidat (urut skor hybrid menurun)."""
    d = d or rag._muat()
    peta = peta or _peta(d)
    ctx = _konteks(pertanyaan, d)
    skor_top = kandidat[0]["skor"] if kandidat else 0.0

    baris = []
    for peringkat, k in enumerate(kandidat, 1):
        i = peta[k["chunk"]["id"]]
        baris.append(
            fitur_satu(
                pertanyaan,
                k["chunk"],
                ctx,
                i,
                k["skor"],
                skor_top,
                peringkat,
            )
        )
    return np.asarray(baris, dtype="float64")


def muat_model():
    global _cache_model
    if _cache_model is None:
        if not MODEL_RERANK.exists():
            raise SystemExit(
                "Model reranker belum ada. Jalankan:\n"
                "  python scripts/train_reranker.py"
            )
        _cache_model = joblib.load(MODEL_RERANK)
    return _cache_model


def retrieve_rerank(pertanyaan, k=8, kandidat=None, user_tier=TANPA_ACL_EVAL):
    """Retrieval hybrid -> rerank. Kembalikan list dengan skor = probabilitas."""
    paket = muat_model()
    pipeline = paket["pipeline"]

    if kandidat is None:
        kandidat = rag.retrieve(pertanyaan, k, user_tier=user_tier)
    if not kandidat:
        return []

    X = matriks_fitur(pertanyaan, kandidat)
    prob = pipeline.predict_proba(X)[:, 1]

    hasil = []
    for k, p in zip(kandidat, prob):
        baru = dict(k)
        baru["skor_hybrid"] = k["skor"]
        baru["prob"] = float(p)
        baru["skor"] = float(p)
        hasil.append(baru)
    hasil.sort(key=lambda x: x["prob"], reverse=True)
    return hasil


def jawab_rerank(pertanyaan, k=8, ambang=None, user_tier=TANPA_ACL_EVAL):
    """Seperti rag.jawab(), tapi urutan & penolakan memakai reranker."""
    paket = muat_model()
    ambang = paket["ambang"] if ambang is None else ambang

    hasil = retrieve_rerank(pertanyaan, k, user_tier=user_tier)
    if not hasil or hasil[0]["prob"] < ambang:
        return rag._tidak_ditemukan()

    teratas = hasil[0]["chunk"]
    judul = teratas.get("heading") or ""
    isi = rag._potong(rag._bersih(teratas["text"]), rag.MAKS_PANJANG_JAWABAN)
    jawaban = f"{judul}: {isi}" if judul and judul != "Umum" else isi

    # Sitasi: chunk dengan probabilitas mendekati teratas, maksimal 2 sumber.
    batas = max(ambang, hasil[0]["prob"] * 0.75)
    sitasi, terlihat = [], set()
    for h in hasil:
        if h["prob"] < batas:
            break
        sumber = h["chunk"]["source"]
        if sumber in terlihat:
            continue
        terlihat.add(sumber)
        sitasi.append(
            {
                "sumber": sumber,
                "bagian": h["chunk"]["heading"],
                "chunk": h["chunk"]["id"],
                "skor": round(h["prob"], 3),
            }
        )
        if len(sitasi) >= 2:
            break

    return {
        "ok": True,
        "jawaban": jawaban,
        "sitasi": sitasi,
        "skor_teratas": round(hasil[0]["prob"], 3),
        "konteks": [h["chunk"] for h in hasil[:2]],
    }
