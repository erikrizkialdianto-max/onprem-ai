"""
Ingest: baca dokumen -> pecah per bagian/judul -> vektor -> simpan index.

Dua representasi disimpan sekaligus (hybrid retrieval):
1. EMBEDDING (model2vec, 256 dimensi) -> menangkap makna & parafrase.
2. TF-IDF kata 1-2 gram               -> menangkap istilah persis (kode, angka).

Jalankan:  python -m onprem_ai ingest
"""

import re
from pathlib import Path

import joblib
import numpy as np
from model2vec import StaticModel
from sklearn.feature_extraction.text import TfidfVectorizer

from onprem_ai import settings
from onprem_ai.rag import acl

DOCS = settings.DOCS_DIR
STORE = settings.INDEX_PATH

MODEL_NAME = settings.MODEL_EMBEDDING
MAKS_KARAKTER = 700
OVERLAP = 120


def direktori_tenant(tenant_id=acl.DEFAULT_TENANT, docs_dir=None):
    """Folder dokumen satu tenant.

    Konvensi: tenant `default` memakai `data/docs` apa adanya (kompatibel
    dengan instalasi lama). Tenant lain memakai `data/docs/tenants/<id>`.
    Folder terpisah mencegah file satu tenant ikut terindeks sebagai tenant
    lain hanya karena kebetulan berada di root yang sama.
    """
    dasar = Path(docs_dir) if docs_dir else DOCS
    if tenant_id == acl.DEFAULT_TENANT:
        return dasar
    khusus = dasar / "tenants" / tenant_id
    if khusus.is_dir():
        return khusus
    if docs_dir:
        return dasar
    raise SystemExit(
        f"Folder dokumen tenant '{tenant_id}' tidak ada: {khusus}. "
        "Buat folder itu, atau jalankan ingest dengan --docs <path>."
    )


def baca_dokumen(docs_dir=None, tenant_id=acl.DEFAULT_TENANT):
    dasar = direktori_tenant(tenant_id, docs_dir)
    hasil = []
    for p in sorted(dasar.glob("**/*")):
        if p.suffix.lower() in {".md", ".txt"}:
            sumber = p.relative_to(dasar).as_posix()
            hasil.append((sumber, p.read_text(encoding="utf-8")))
    return hasil


def _bersih_baris(baris):
    baris = re.sub(r"^[>*\-\s]+", "", baris).strip()
    baris = re.sub(r"^\d+[.)]\s+", "", baris).strip()
    return baris


def bagian_markdown(teks):
    """Pecah dokumen per judul Markdown. Kembalikan list (judul, list_baris)."""
    bagian, judul, buf = [], "Umum", []
    for baris in teks.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", baris)
        if m:
            if any(b.strip() for b in buf):
                bagian.append((judul, buf))
            judul, buf = m.group(2).strip(), []
        else:
            buf.append(baris)
    if any(b.strip() for b in buf):
        bagian.append((judul, buf))
    return bagian


def pecah_bagian(judul, baris, maks=MAKS_KARAKTER, overlap=OVERLAP):
    """Gabungkan unit kalimat sebuah bagian menjadi chunk berukuran maks.

    Baris tabel Markdown (`| ... |`) diperlakukan sebagai SATU unit dan tidak
    pernah dipecah di tengah baris. Memotong tabel membuat harga dan kolom
    kehilangan pasangannya, sehingga retrieval bisa mengutip harga produk yang
    salah. Tabel yang lebih panjang dari `maks` tetap disimpan utuh sebagai
    chunk tersendiri.
    """
    unit = []
    tabel = []

    def _tutup_tabel():
        if tabel:
            unit.append(" ".join(tabel))
            tabel.clear()

    for b in baris:
        b = _bersih_baris(b)
        if not b:
            continue
        if b.startswith("|"):
            tabel.append(b)
            continue
        _tutup_tabel()
        for kal in re.split(r"(?<=[.!?])\s+", b):
            kal = kal.strip()
            if kal:
                unit.append(kal)
    _tutup_tabel()

    if not unit:
        return []

    chunks, buf = [], ""
    for kal in unit:
        if len(buf) + len(kal) + 1 <= maks:
            buf = (buf + " " + kal).strip()
            continue
        if buf:
            chunks.append(buf)
            ekor = buf[-overlap:]
            sp = ekor.find(" ")
            ekor = ekor[sp + 1 :] if sp >= 0 else ""
        else:
            ekor = ""
        buf = (ekor + " " + kal).strip()
        # Tabel utuh: jangan pernah dipecah per kata.
        if kal.startswith("|"):
            if len(buf) > maks:
                if buf != kal:
                    chunks.append(buf[: -len(kal)].strip())
                chunks.append(kal)
                buf = ""
            continue
        while len(buf) > maks:
            potong = buf[:maks]
            sp = potong.rfind(" ")
            if sp > maks * 0.6:
                potong = potong[:sp]
            chunks.append(potong)
            buf = buf[len(potong) :].strip()
    if buf:
        chunks.append(buf)
    return chunks


def bangun_index(tenant_id=acl.DEFAULT_TENANT, docs_dir=None):
    acl.validasi_tenant(tenant_id)
    dokumen = baca_dokumen(docs_dir, tenant_id)
    if not dokumen:
        raise SystemExit(f"Tidak ada dokumen untuk tenant '{tenant_id}'")

    chunks = []
    for sumber, teks in dokumen:
        # Penomoran harus unik per dokumen. Sebelumnya nomor reset di setiap
        # judul, sehingga beberapa chunk berbagi id yang sama
        # (mis. faq_operasional.md#0) dan lookup berdasarkan id jadi salah.
        # `tenant_id::` membuat dua tenant dengan nama file sama tidak
        # bertabrakan di index maupun payload Qdrant.
        nomor = 0
        for judul, baris in bagian_markdown(teks):
            for potongan in pecah_bagian(judul, baris):
                chunks.append(
                    {
                        "id": f"{tenant_id}::{sumber}#{nomor}",
                        "source": sumber,
                        "tenant_id": tenant_id,
                        "heading": judul,
                        "text": potongan,
                    }
                )
                nomor += 1

    teks_vektor = [f"{c['heading']}. {c['text']}" for c in chunks]

    print("Memuat model embedding...")
    model = StaticModel.from_pretrained(MODEL_NAME)
    embeddings = np.asarray(model.encode(teks_vektor), dtype="float32")
    # Normalisasi supaya cosine = dot product biasa.
    embeddings /= np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-9

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
    matriks = vectorizer.fit_transform(teks_vektor)

    STORE.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "chunks": chunks,
            "embeddings": embeddings,
            "model_name": MODEL_NAME,
            "vectorizer": vectorizer,
            "matrix": matriks,
        },
        STORE,
    )

    print("=== INGEST SELESAI ===")
    print(f"Tenant    : {tenant_id}")
    print(f"Dokumen   : {len(dokumen)}")
    print(f"Chunk     : {len(chunks)}")
    print(f"Embedding : {embeddings.shape[0]} x {embeddings.shape[1]}")
    print(f"TF-IDF    : {matriks.shape[1]} fitur")
    print(f"Index     : {STORE}")
    print()
    for sumber, _ in dokumen:
        n = sum(1 for c in chunks if c["source"] == sumber)
        print(f"  {sumber:32s} {n} chunk")


if __name__ == "__main__":
    bangun_index()
