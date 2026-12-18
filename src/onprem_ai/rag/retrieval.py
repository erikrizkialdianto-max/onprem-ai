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

import joblib
import numpy as np
from model2vec import StaticModel
from sklearn.metrics.pairwise import cosine_similarity

from onprem_ai import settings
from onprem_ai.rag import acl, answerability
from onprem_ai.rag.acl import TANPA_ACL_EVAL

STORE = settings.INDEX_PATH

BOBOT_EMBEDDING = 0.55
BOBOT_TFIDF = 0.20
BOBOT_COVERAGE = 0.20
BOBOT_JUDUL = 0.05
SKOR_MIN = 0.22
MIN_COVERAGE = 0.25
MAKS_PANJANG_JAWABAN = 700

STOPWORD = {
    "apa",
    "apakah",
    "berapa",
    "bagaimana",
    "kapan",
    "siapa",
    "dimana",
    "mengapa",
    "kenapa",
    "adalah",
    "akan",
    "atau",
    "dengan",
    "dari",
    "dalam",
    "pada",
    "untuk",
    "yang",
    "ini",
    "itu",
    "juga",
    "bisa",
    "dapat",
    "harus",
    "saja",
    "tidak",
    "agar",
    "oleh",
    "secara",
    "cara",
    "jika",
    "bila",
    "perusahaan",
    "toko",
    "sistem",
    "data",
    "dan",
    "di",
    "ke",
    "the",
    "and",
    "for",
    "with",
    "per",
    "nya",
    "ada",
    "hal",
}

_cache = None
_model = None


def _muat():
    global _cache
    if _cache is None:
        if not STORE.exists():
            raise RuntimeError("Index belum ada. Jalankan: python -m onprem_ai ingest")
        _cache = joblib.load(STORE)
    return _cache


def _muat_model():
    global _model
    if _model is None:
        _model = StaticModel.from_pretrained(_muat()["model_name"])
    return _model


def hangatkan():
    """Muat index + model embedding lebih awal (dipakai startup server).

    Tanpa ini, pertanyaan pertama setelah server nyala menanggung biaya
    muat model (~20 detik di mesin uji) dan tampak menggantung di UI.
    Kegagalan di sini tidak fatal: pemanggil boleh melanjutkan dan
    `retrieve` akan mencoba memuat lagi saat ada pertanyaan.
    """
    _muat()
    model = _muat_model()
    # Encode dummy memanaskan jalur tokenisasi+embedding yang sama dengan
    # pertanyaan sungguhan; muat model saja meninggalkan biaya first-encode
    # (~10 detik) pada request pertama.
    try:
        model.encode(["uji hangat"])
    except Exception:
        pass
    return True


def _kata(teks):
    """Ambil kata penting. Batas panjang 2 supaya 'MFA', 'API', 'VPN' ikut."""
    return {
        w for w in re.findall(r"\w+", teks.lower()) if len(w) >= 2 and w not in STOPWORD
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


def _nilai_chunk(chunk, istilah, bobot, total_bobot, sim_emb, sim_tfidf):
    """Satu skor hybrid untuk satu chunk. Dipakai jalur numpy dan Qdrant."""
    kata_isi = _kata(chunk["heading"] + " " + chunk["text"])
    cocok = istilah & kata_isi
    bobot_cocok = sum(bobot(w) for w in cocok)
    coverage = bobot_cocok / total_bobot

    kata_judul = _kata(chunk["heading"])
    judul_hit = len(istilah & kata_judul) / len(istilah) if istilah else 0.0

    skor = (
        BOBOT_EMBEDDING * float(sim_emb)
        + BOBOT_TFIDF * float(sim_tfidf)
        + BOBOT_COVERAGE * coverage
        + BOBOT_JUDUL * judul_hit
    )
    return {
        "chunk": chunk,
        "skor": skor,
        "skor_embedding": float(sim_emb),
        "overlap": len(cocok),
        "coverage": coverage,
    }


def retrieve(pertanyaan, k=4, user_tier=TANPA_ACL_EVAL, tenant_id=acl.DEFAULT_TENANT):
    """Hybrid retrieval: 55% embedding + 20% TF-IDF + 20% coverage + 5% judul.

    user_tier=TANPA_ACL_EVAL  -> semua chunk (hanya untuk evaluasi).
    user_tier diisi -> chunk di luar tier disaring dulu.
    tenant_id       -> hanya chunk tenant ini yang pernah diskor.
    """
    d = _muat()
    model = _muat_model()

    idx = np.arange(len(d["chunks"]))
    if user_tier is not TANPA_ACL_EVAL:
        boleh = set(acl.tier_terlihat(user_tier))
        idx = np.array(
            [
                i
                for i, c in enumerate(d["chunks"])
                if (c.get("tenant_id") or acl.DEFAULT_TENANT) == tenant_id
                and acl.tier_dokumen(c["source"], tenant_id) in boleh
            ],
            dtype=int,
        )
        if idx.size == 0:
            return []

    vektor = np.asarray(model.encode([pertanyaan]), dtype="float32")[0]
    vektor /= np.linalg.norm(vektor) + 1e-9
    sim_embedding = d["embeddings"][idx] @ vektor

    q = d["vectorizer"].transform([pertanyaan])
    sim_tfidf = cosine_similarity(q, d["matrix"][idx])[0]

    istilah = _kata(pertanyaan)
    bobot = _bobot_kata(d)
    total_bobot = sum(bobot(w) for w in istilah) or 1.0

    kandidat = [
        _nilai_chunk(
            d["chunks"][i], istilah, bobot, total_bobot, sim_embedding[j], sim_tfidf[j]
        )
        for j, i in enumerate(idx)
    ]

    kandidat.sort(key=lambda x: x["skor"], reverse=True)
    return kandidat[:k]


def retrieve_qdrant(
    pertanyaan,
    k=4,
    sumber_diizinkan=None,
    user_tier=TANPA_ACL_EVAL,
    tenant_id=acl.DEFAULT_TENANT,
):
    """Sama seperti retrieve(), tapi kandidat vektor diambil dari Qdrant.

    user_tier        -> filter payload 'access_tier' di dalam query.
    sumber_diizinkan -> filter payload 'source_file' (pembatasan tambahan).
    tenant_id        -> filter payload 'tenant_id' di dalam query.
    """
    from onprem_ai.rag import store as qdrant  # impor lokal: jalur numpy tetap
    #                                           jalan tanpa qdrant-client

    d = _muat()
    model = _muat_model()

    v = np.asarray(model.encode([pertanyaan]), dtype="float32")[0]
    v /= np.linalg.norm(v) + 1e-9

    batas = max(k * 5, 20)
    titik = qdrant.cari(v, batas, user_tier, sumber_diizinkan, tenant_id)
    # E.15: peta ID->index chunk untuk akselerasi lookup di retrieve_qdrant
    peta = {c["id"]: i for i, c in enumerate(d["chunks"])}

    if not titik:
        return []

    # Kalau user_tier evaluasi, lewati filter tier Qdrant juga.
    # Pemeriksaan ulang memakai `source_file` (nama kunci payload), bukan
    # `source`. Kunci yang salah membuat tier dokumen tak dikenal -> default
    # restricted -> semua kandidat user public tersaring dan idx kosong.
    if user_tier is not TANPA_ACL_EVAL:
        boleh = set(acl.tier_terlihat(user_tier))
        titik = [
            p
            for p in titik
            if acl.tier_dokumen(p.payload.get("source_file", ""), tenant_id) in boleh
            and (p.payload.get("tenant_id") or acl.DEFAULT_TENANT) == tenant_id
        ]

    # Buang titik yang tidak ada di index joblib (mis. Qdrant basi) supaya
    # skor dan idx tetap sejajar.
    pasangan = [
        (peta[p.payload["id"]], p) for p in titik if p.payload.get("id") in peta
    ]
    if not pasangan:
        return []
    idx = [i for i, _ in pasangan]
    sim_emb = [float(p.score) for _, p in pasangan]

    q = d["vectorizer"].transform([pertanyaan])
    sim_tfidf = cosine_similarity(q, d["matrix"][idx])[0]

    istilah = _kata(pertanyaan)
    bobot = _bobot_kata(d)
    total_bobot = sum(bobot(w) for w in istilah) or 1.0

    kandidat = [
        _nilai_chunk(d["chunks"][i], istilah, bobot, total_bobot, e, t)
        for i, e, t in zip(idx, sim_emb, sim_tfidf)
    ]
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


def _tidak_ditemukan(alasan=None):
    hasil = {
        "ok": True,
        "jawaban": "Maaf, informasi tersebut tidak ditemukan di dokumen yang tersedia.",
        "sitasi": [],
        "skor_teratas": 0.0,
        "konteks": [],
    }
    if alasan:
        hasil["alasan"] = alasan
    return hasil


def _minta_daftar(pertanyaan: str) -> bool:
    return bool(
        re.search(
            r"\b(?:apa\s+saja|sebutkan|daftar|apa\s+yang\s+termasuk)\b",
            pertanyaan.lower(),
        )
    )


def _minta_cara(pertanyaan: str) -> bool:
    return bool(re.search(r"\b(?:bagaimana|cara|langkah)\b", pertanyaan.lower()))


def _skor_daftar(teks: str, heading: str = "", pertanyaan: str | None = None) -> int:
    """Chunk yang memuat enumerasi lebih layak untuk pertanyaan 'apa saja'.

    Bonus heading: jumlah koma/"atau" di chunk daftar yang salah bisa lebih
    besar daripada di chunk yang benar; token pertanyaan yang muncul di
    heading chunk ("Fase 6 - Pengujian") adalah sinyal bagian yang tepat.
    """
    t = teks or ""
    skor = len(re.findall(r"\b(?:atau|serta)\b", t, re.I)) + t.count(";")
    if len(re.findall(r",\s", t)) >= 2:
        skor += 1
    if pertanyaan and heading:
        kata_heading = set(answerability._token(heading))
        skor += 2 * sum(
            1
            for token in set(answerability._token(pertanyaan))
            if len(token) >= 3 and answerability._cocok_teks(token, kata_heading)
        )
    return skor


def _skor_cara(pertanyaan: str, teks: str) -> int:
    """Chunk yang memuat kalimat imperatif dari kata kerja pertanyaan.

    "Bagaimana cara mencatat keberatan?" sebaiknya dijawab kalimat
    "Catat keberatan ...", bukan bagian yang hanya menyebut kata "catatan".
    """
    tokens = answerability._token(pertanyaan)
    for seg in answerability._segmen(teks):
        awal = re.findall(r"[A-Za-z]+", seg)
        if not awal:
            continue
        for t in tokens:
            if len(t) < 4:
                continue
            if answerability._cocok(t, awal[0]):
                return 1
    return 0


def _pilih_kandidat(pertanyaan: str, kandidat: list[dict]) -> dict:
    """Pilih di antara chunk yang lolos gerbang.

    Heuristik hanya berlaku untuk kandidat yang skornya berdekatan (>=70% skor
    teratas). Tanpa batas ini, chunk yang jauh lebih rendah bisa menang hanya
    karena kebetulan memuat lebih banyak kata "atau".
    """
    teratas = kandidat[0]
    dekat = [h for h in kandidat if h["skor"] >= teratas["skor"] * 0.7]
    if answerability.jenis_jawaban(pertanyaan) in (
        answerability.DURASI,
        answerability.TANGGAL,
        answerability.PERSEN,
    ):
        # Di antara yang lolos, bukti yang menempel pada subjek pertanyaan
        # lebih layak daripada durasi/tanggal milik kalimat lain.
        return min(
            dekat,
            key=lambda h: (
                answerability.jarak_bukti_terdekat(pertanyaan, h["chunk"]["text"]),
                -h["skor"],
            ),
        )
    if _minta_daftar(pertanyaan):
        return max(
            dekat,
            key=lambda h: (
                _skor_daftar(
                    h["chunk"]["text"],
                    h["chunk"].get("heading") or "",
                    pertanyaan,
                ),
                h["skor"],
            ),
        )
    if _minta_cara(pertanyaan):
        return max(
            dekat,
            key=lambda h: (
                _skor_cara(pertanyaan, h["chunk"]["text"]),
                h["skor"],
            ),
        )
    return teratas


def jawab(
    pertanyaan,
    k=4,
    *,
    backend="numpy",
    sumber_diizinkan=None,
    user_tier=acl.RESTRICTED,
    veto=None,
    tenant_id=acl.DEFAULT_TENANT,
):
    """Ambil chunk teratas dan kembalikan sebagai jawaban bersitasi.

    backend="numpy"  -> pencarian vektor di memori (default, tanpa dependensi).
    backend="qdrant" -> pencarian vektor lewat Qdrant; mendukung filter dokumen.
    user_tier        -> "restricted" (default, akses penuh staf) atau "public".
                        Pada kedua backend, dokumen di luar tier tidak pernah
                        ikut diskor.
    veto             -> callable opsional (sumber, user_tier) -> alasan|None.
                        Dipanggil sebelum jawaban disusun; alasan apa pun
                        membuat hasil menjadi penolakan tanpa sitasi.
    """
    if sumber_diizinkan and backend != "qdrant":
        raise ValueError("filter sumber_diizinkan hanya didukung backend='qdrant'")

    # Ambil lebih dalam dari k: pool awal tetap 3 teratas, tetapi bila tidak
    # ada yang lolos gerbang answerability, kandidat peringkat 4-8 boleh
    # diperiksa (chunk yang benar bisa berada di bawah chunk se-topik yang
    # tidak memuat bukti bertipe, mis. paragraf pembuka vs kalimat berlaku).
    kedalaman = max(k, 8)
    if backend == "qdrant":
        hasil = retrieve_qdrant(
            pertanyaan, kedalaman, sumber_diizinkan, user_tier, tenant_id
        )
    else:
        hasil = retrieve(pertanyaan, kedalaman, user_tier, tenant_id)

    if not hasil or hasil[0]["skor"] < SKOR_MIN:
        kosong = _tidak_ditemukan("tidak ada chunk yang cukup relevan")
        kosong["user_tier"] = user_tier
        return kosong

    # Catatan: dulu ada gerbang tambahan "overlap == 0 dan coverage rendah".
    # Gerbang itu menolak parafrase sah yang tidak berbagi kata dengan dokumen
    # (mis. "mengembalikan data" vs "dipulihkan dengan tarik data"). Sekarang
    # kelayakan jawab diperiksa per chunk oleh answerability, termasuk sinonim
    # domain, sehingga gerbang leksikal di sini hanya menduplikasi keputusan.
    # Kandidat yang layak diperiksa. Recall@3 pada set besar 100%, jadi
    # memeriksa tiga teratas memungkinkan chunk yang benar (mis. tabel harga)
    # dipakai walau peringkat hybrid-nya sedikit di bawah chunk produk.
    kandidat = [h for h in hasil[:3] if h["skor"] >= SKOR_MIN]
    if not kandidat:
        kosong = _tidak_ditemukan("tidak ada chunk yang cukup relevan")
        kosong["user_tier"] = user_tier
        return kosong

    if veto is not None:
        alasan_veto = veto({h["chunk"]["source"] for h in kandidat}, user_tier)
        if alasan_veto:
            kosong = _tidak_ditemukan(alasan_veto)
            kosong["user_tier"] = user_tier
            kosong["skor_teratas"] = round(hasil[0]["skor"], 3)
            return kosong

    lulus = []
    alasan_terakhir = None
    for h in kandidat:
        alasan = answerability.periksa(
            pertanyaan, [h["chunk"]["text"]], h["chunk"].get("heading") or ""
        )
        if alasan is None:
            lulus.append(h)
        else:
            alasan_terakhir = alasan

    if not lulus:
        # Pool diperluas selebar yang sudah diambil: gerbang per-chunk dan
        # veto akhir tetap diterapkan penuh, hanya urutan periksa yang
        # diperdalam. Ini bukan pelonggaran ambang.
        tambahan = [h for h in hasil[3:8] if h["skor"] >= SKOR_MIN]
        if tambahan and veto is not None:
            if veto({h["chunk"]["source"] for h in tambahan}, user_tier):
                tambahan = []
        for h in tambahan:
            alasan = answerability.periksa(
                pertanyaan, [h["chunk"]["text"]], h["chunk"].get("heading") or ""
            )
            if alasan is None:
                lulus.append(h)
            else:
                alasan_terakhir = alasan

    if not lulus:
        kosong = _tidak_ditemukan(
            alasan_terakhir or "tidak ada chunk yang didukung bukti"
        )
        kosong["user_tier"] = user_tier
        kosong["skor_teratas"] = round(hasil[0]["skor"], 3)
        return kosong

    terpilih = _pilih_kandidat(pertanyaan, lulus)

    teratas = terpilih["chunk"]
    judul = teratas.get("heading") or ""
    isi = _potong(_bersih(teratas["text"]), MAKS_PANJANG_JAWABAN)
    jawaban = f"{judul}: {isi}" if judul and judul != "Umum" else isi

    # Sitasi: chunk terpilih + satu kandidat terdekat sebagai konteks.
    relevan = [terpilih]
    for h in hasil:
        if h is terpilih:
            continue
        if h["skor"] >= max(SKOR_MIN, terpilih["skor"] * 0.92):
            relevan.append(h)
            break

    sitasi, terlihat = [], set()
    for h in relevan:
        sumber = h["chunk"]["source"]
        if sumber in terlihat:
            continue
        terlihat.add(sumber)
        sitasi.append(
            {
                "sumber": sumber,
                "bagian": h["chunk"]["heading"],
                "chunk": h["chunk"]["id"],
                "tier": acl.tier_dokumen(sumber, tenant_id),
                "skor": round(h["skor"], 3),
            }
        )

    return {
        "ok": True,
        "jawaban": jawaban,
        "sitasi": sitasi,
        "skor_teratas": round(hasil[0]["skor"], 3),
        "user_tier": user_tier,
        "konteks": [h["chunk"] for h in relevan],
    }
