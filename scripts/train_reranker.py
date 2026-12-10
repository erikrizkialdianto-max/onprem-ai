"""
Latih reranker: buat pertanyaan sintetis -> pasangan (pertanyaan, chunk) -> LogisticRegression.

Kenapa pertanyaan sintetis:
Korpus ini hanya 25 chunk dan tidak punya log pertanyaan pengguna. Supaya ada
data latih, setiap chunk dibuatkan satu pertanyaan oleh LLM lokal (Ollama).
Label positif = chunk sumber, negatif = kandidat lain dari retrieval hybrid
(hard negative, bukan chunk acak).

Batas metode yang harus ditulis di README:
- Pertanyaan latih dibuat model, bukan manusia -> distribusinya berbeda.
- Hanya 25 pertanyaan + 12 jebakan. Angka CV karena itu kasar.
- Set uji bersih (eval_bersih.py) TIDAK dipakai untuk memilih ambang.

Jalankan:
  python scripts/train_reranker.py --buat     # sekali, butuh Ollama
  python scripts/train_reranker.py            # latih + CV + simpan
"""

import argparse
import json
import re
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from onprem_ai.rag.acl import TANPA_ACL_EVAL

BASE = Path(__file__).resolve().parent
import _bootstrap  # noqa: F401

from onprem_ai import settings
from onprem_ai.rag import rerank  # noqa: E402
from onprem_ai.rag import retrieval as rag  # noqa: E402

DATA = settings.PERTANYAAN_LATIH
KANDIDAT = 8

# Jebakan latih. Sengaja TIDAK memakai kata kunci jebakan uji
# ("saham", "omzet", "gaji", "pemilik") supaya evaluasi tetap menguji
# generalisasi, bukan hafalan kata.
JEBAKAN = [
    "Berapa jumlah karyawan tetap perusahaan?",
    "Di mana kantor pusat perusahaan berada?",
    "Siapa direktur utama saat ini?",
    "Kapan perusahaan didirikan?",
    "Apa nomor NPWP perusahaan?",
    "Siapa vendor cloud yang dipakai?",
    "Berapa laba bersih tahun ini?",
    "Apa alamat email HRD?",
    "Berapa jumlah cabang di luar kota?",
    "Siapa auditor eksternal perusahaan?",
    "Berapa anggaran pemasaran bulanan?",
    "Apa visi dan misi perusahaan?",
]

PROMPT = """Teks ini diambil dari dokumen internal perusahaan:

\"\"\"{teks}\"\"\"

Tulis SATU pertanyaan dalam Bahasa Indonesia, maksimal 12 kata, yang jawabannya
ada di teks itu. Jangan menyalin judul bagian. Jangan memberi penjelasan.
Tulis pertanyaannya saja, diakhiri tanda tanya."""


def _rapikan(t):
    t = (t or "").strip().splitlines()[0] if (t or "").strip() else ""
    t = re.sub(r"^(pertanyaan|q)\s*[:.\-]\s*", "", t, flags=re.I)
    t = t.strip().strip('"').strip("'")
    if t and not t.endswith("?"):
        t += "?"
    return t


def buat_data():
    from onprem_ai.rag.generate import _panggil_ollama

    d = rag._muat()
    hasil = []
    for n, chunk in enumerate(d["chunks"], 1):
        teks = f"{chunk['heading']}. {chunk['text']}"[:900]
        data = _panggil_ollama(
            PROMPT.format(teks=teks),
            num_predict=48,
            timeout=600,
        )
        tanya = _rapikan(data.get("response"))
        kata = len(tanya.split())
        status = "ok" if 3 <= kata <= 18 else "SKIP"
        print(f"[{n:2d}/{len(d['chunks'])}] {status:4s} {tanya[:70]}")
        if status == "ok":
            hasil.append(
                {
                    "pertanyaan": tanya,
                    "chunk_id": chunk["id"],
                    "chunk_index": n - 1,
                    "jenis": "dalam",
                }
            )

    for t in JEBAKAN:
        hasil.append({"pertanyaan": t, "chunk_id": None, "jenis": "luar"})

    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(
        json.dumps(hasil, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nTersimpan: {DATA} ({len(hasil)} pertanyaan)")


def _pasangan(butir, d):
    """Ambil kandidat + label untuk satu pertanyaan latih."""
    semua = rag.retrieve(
        butir["pertanyaan"], len(d["chunks"]), user_tier=TANPA_ACL_EVAL
    )
    kandidat = semua[:KANDIDAT]
    gold = butir["chunk_id"]
    if gold and all(k["chunk"]["id"] != gold for k in kandidat):
        for k in semua:
            if k["chunk"]["id"] == gold:
                kandidat.append(k)
                break
    X = rerank.matriks_fitur(butir["pertanyaan"], kandidat, d)
    y = np.array([1 if k["chunk"]["id"] == gold else 0 for k in kandidat])
    return X, y


def latih():
    if not DATA.exists():
        raise SystemExit("Data latih belum ada. Jalankan: --buat")

    butir = json.loads(DATA.read_text(encoding="utf-8"))
    d = rag._muat()

    X, y, grup, nama_grup, batas = [], [], [], [], []
    mulai = 0
    for i, b in enumerate(butir):
        Xb, yb = _pasangan(b, d)
        X.append(Xb)
        y.append(yb)
        grup.extend([i] * len(yb))
        nama_grup.append(b)
        batas.append((mulai, mulai + len(yb)))
        mulai += len(yb)

    X = np.vstack(X)
    y = np.concatenate(y)
    grup = np.asarray(grup)
    print(f"Pasangan latih : {len(y)} baris, {len(butir)} pertanyaan")
    print(f"Positif/negatif: {int(y.sum())}/{int((1 - y).sum())}")
    print(f"Fitur          : {len(rerank.NAMA_FITUR)}")

    def buat_pipeline():
        return Pipeline(
            [
                ("skala", StandardScaler()),
                (
                    "lr",
                    LogisticRegression(
                        class_weight="balanced",
                        max_iter=2000,
                        C=1.0,
                    ),
                ),
            ]
        )

    # --- Cross-validation per pertanyaan (GroupKFold) ---
    oof = np.zeros(len(y))
    gkf = GroupKFold(n_splits=5)
    for tr, te in gkf.split(X, y, grup):
        p = buat_pipeline().fit(X[tr], y[tr])
        oof[te] = p.predict_proba(X[te])[:, 1]

    # Akurasi peringkat: chunk benar memperoleh prob tertinggi?
    benar_rank = 0
    prob_maks_dalam, prob_maks_luar = [], []
    for b, (awal, akhir) in zip(butir, batas):
        seg = oof[awal:akhir]
        seg_y = y[awal:akhir]
        puncak = float(seg.max())
        if b["jenis"] == "luar":
            prob_maks_luar.append(puncak)
        else:
            prob_maks_dalam.append(puncak)
            if seg_y[np.argmax(seg)] == 1:
                benar_rank += 1

    print(
        f"\nRank-1 (CV)    : {benar_rank}/{len(prob_maks_dalam)} "
        f"({benar_rank / len(prob_maks_dalam) * 100:.1f}%)"
    )

    # Pilih ambang: recall dalam-domain >= 92%, lalu tolak jebakan sebanyak mungkin.
    kandidat_ambang = np.round(np.arange(0.05, 0.96, 0.01), 2)
    dalam = np.array(prob_maks_dalam)
    luar = np.array(prob_maks_luar)
    pilihan = None
    for t in kandidat_ambang:
        recall = float((dalam >= t).mean())
        if recall >= 0.92:
            tolak = float((luar < t).mean())
            if pilihan is None or tolak > pilihan[1]:
                pilihan = (float(t), tolak, recall)
    ambang, tolak_luar, recall_dalam = pilihan or (0.5, 0.0, 0.0)
    print(f"Ambang dipilih : {ambang:.2f}")
    print(f"  recall dalam-domain (CV) : {recall_dalam * 100:.1f}%")
    print(f"  jebakan ditolak  (CV)    : {tolak_luar * 100:.1f}%")

    # --- Model final ---
    model = buat_pipeline().fit(X, y)
    koef = model.named_steps["lr"].coef_[0]
    urut = sorted(zip(rerank.NAMA_FITUR, koef), key=lambda x: abs(x[1]), reverse=True)
    print("\nBobot fitur (|terbesar| dulu):")
    for nama, w in urut:
        print(f"  {nama:16s} {w:+.3f}")

    rerank.MODEL_RERANK.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "pipeline": model,
            "ambang": ambang,
            "fitur": rerank.NAMA_FITUR,
            "meta": {
                "n_pertanyaan": len(butir),
                "n_pasangan": int(len(y)),
                "rank1_cv": benar_rank / len(prob_maks_dalam),
                "recall_cv": recall_dalam,
                "tolak_cv": tolak_luar,
            },
        },
        rerank.MODEL_RERANK,
    )
    print(f"\nModel tersimpan: {rerank.MODEL_RERANK}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--buat", action="store_true", help="buat pertanyaan sintetis")
    a = ap.parse_args()
    if a.buat:
        buat_data()
    else:
        latih()
