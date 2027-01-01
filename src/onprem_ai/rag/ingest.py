"""
Ingest: baca dokumen -> pecah per bagian/judul -> vektor -> simpan index.

Dua representasi disimpan sekaligus (hybrid retrieval):
1. EMBEDDING (model2vec, 256 dimensi) -> menangkap makna & parafrase.
2. TF-IDF kata 1-2 gram               -> menangkap istilah persis (kode, angka).

Jalankan:  python -m onprem_ai ingest
"""

import html as html_lib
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
    # Tenant default tidak boleh ikut membaca folder tenant lain. Tanpa
    # pengecualian ini, `data/docs/tenants/<id>/*.md` akan terindeks sebagai
    # dokumen tenant default dan bisa membocorkan isi tenant lain.
    folder_tenant = dasar / "tenants"
    hasil = []
    for p in sorted(dasar.glob("**/*")):
        if p.suffix.lower() not in {".md", ".txt"}:
            continue
        if tenant_id == acl.DEFAULT_TENANT and p.is_relative_to(folder_tenant):
            continue
        sumber = p.relative_to(dasar).as_posix()
        hasil.append((sumber, p.read_text(encoding="utf-8")))
    return hasil


_BARIS_METADATA = re.compile(r"^(Sumber|Diambil):\s*\S+")


def bersihkan_teks_sumber(teks: str) -> str:
    """Bersihkan teks sumber sebelum dipecah: decode entitas HTML dan buang
    baris metadata crawl (Sumber:/Diambil:) serta chrome situs. Metadata
    crawl yang sah kini tinggal di berkas .meta.json, bukan isi dokumen."""
    teks = html_lib.unescape(teks or "")
    baris = []
    for b in teks.splitlines():
        polos = b.strip()
        if _BARIS_METADATA.match(polos) or polos.upper() == "HUBUNGI KAMI":
            continue
        baris.append(b)
    return "\n".join(baris)


def _bersih_baris(baris):
    baris = re.sub(r"^[>*\-\s]+", "", baris).strip()
    baris = re.sub(r"^\d+[.)]\s+", "", baris).strip()
    return baris


def bagian_markdown(teks):
    """Pecah dokumen per judul Markdown. Kembalikan list (judul, list_baris).

    Bagian yang isinya hanya judul/tanggal/metadata (<80 karakter efektif)
    TIDAK menjadi chunk sendiri: barisnya digabung ke bagian berikutnya,
    supaya judul ikut terbawa chunk isi di bawahnya dan tidak mengotori
    peringkat retrieval sebagai chunk kosong.
    """
    mentah, judul, buf = [], "Umum", []
    for baris in teks.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", baris)
        if m:
            if any(b.strip() for b in buf):
                mentah.append((judul, buf))
            judul, buf = m.group(2).strip(), []
        else:
            buf.append(baris)
    if any(b.strip() for b in buf):
        mentah.append((judul, buf))

    bagian = []
    prefix = []
    for judul_bagian, baris_bagian in mentah:
        isi = "\n".join(baris_bagian).strip()
        if len(isi) < 80 and not isi.startswith("|"):
            prefix.extend(baris_bagian)
            continue
        bagian.append((judul_bagian, prefix + baris_bagian))
        prefix = []
    if prefix and bagian:
        judul_terakhir, baris_terakhir = bagian[-1]
        bagian[-1] = (judul_terakhir, baris_terakhir + prefix)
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


def daftar_tenant(docs_dir=None):
    """Tenant yang punya folder dokumen, selalu termasuk `default`."""
    dasar = Path(docs_dir) if docs_dir else DOCS
    folder = dasar / "tenants"
    tenant = [acl.DEFAULT_TENANT]
    if folder.is_dir():
        tenant += sorted(p.name for p in folder.iterdir() if p.is_dir())
    return tenant


def _chunks_tenant(tenant_id, docs_dir=None):
    dokumen = baca_dokumen(docs_dir, tenant_id)
    chunks = []
    for sumber, teks in dokumen:
        # Penomoran harus unik per dokumen. Sebelumnya nomor reset di setiap
        # judul, sehingga beberapa chunk berbagi id yang sama
        # (mis. faq_operasional.md#0) dan lookup berdasarkan id jadi salah.
        # `tenant_id::` membuat dua tenant dengan nama file sama tidak
        # bertabrakan di index maupun payload Qdrant.
        # Metadata topik: chunk artikel mitra agen + entri kurasi hanya boleh
        # masuk konteks untuk pertanyaan yang menyebut agen/mitra
        # (ditegakkan di retrieval/generate, bukan daftar kata terlarang).
        topik = (
            "agen"
            if (sumber == "tanya-jawab-syarat-agen.md" or "mitra-agen" in sumber)
            else "umum"
        )
        nomor = 0
        for judul, baris in bagian_markdown(bersihkan_teks_sumber(teks)):
            for potongan in pecah_bagian(judul, baris):
                # Chunk nyaris kosong (judul/tanggal/menu situs) tidak pernah
                # menjawab apa pun, tetapi skor embeddingnya tinggi karena
                # isinya kata-kata judul yang sama dengan pertanyaan —
                # mereka memenuhi peringkat atas dan mendorong chunk isi
                # keluar dari top-k. Baris tabel selalu dipertahankan.
                if len(potongan.strip()) < 80 and not potongan.lstrip().startswith("|"):
                    continue
                chunks.append(
                    {
                        "id": f"{tenant_id}::{sumber}#{nomor}",
                        "source": sumber,
                        "tenant_id": tenant_id,
                        "heading": judul,
                        "text": potongan,
                        "topik": topik,
                    }
                )
                nomor += 1
    return dokumen, chunks


def bangun_index(tenant_id=None, docs_dir=None):
    """Bangun index hybrid untuk satu tenant, atau semua tenant bila None."""
    if tenant_id is None:
        daftar = daftar_tenant(docs_dir)
    else:
        acl.validasi_tenant(tenant_id)
        daftar = [tenant_id]

    chunks = []
    jumlah_dokumen = 0
    for tenant in daftar:
        dokumen, potongan = _chunks_tenant(tenant, docs_dir)
        if not dokumen:
            if tenant == acl.DEFAULT_TENANT:
                raise SystemExit(f"Tidak ada dokumen untuk tenant '{tenant}'")
            print(f"  (lewati tenant '{tenant}': tidak ada dokumen)")
            continue
        chunks += potongan
        jumlah_dokumen += len(dokumen)

    if not chunks:
        raise SystemExit("Tidak ada dokumen untuk diindeks.")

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
    print(f"Tenant    : {', '.join(daftar)}")
    print(f"Dokumen   : {jumlah_dokumen}")
    print(f"Chunk     : {len(chunks)}")
    print(f"Embedding : {embeddings.shape[0]} x {embeddings.shape[1]}")
    print(f"TF-IDF    : {matriks.shape[1]} fitur")
    print(f"Index     : {STORE}")
    print()
    for sumber in sorted({c["source"] for c in chunks}):
        n = sum(1 for c in chunks if c["source"] == sumber)
        print(f"  {sumber:32s} {n} chunk")


if __name__ == "__main__":
    bangun_index()
