"""Uji jalur Qdrant: filter tier dan payload yang menyaring habis kandidat.

Regresi: `retrieve_qdrant` pernah membaca `payload["source"]`, padahal payload
Qdrant memakai `source_file`. Kunci yang salah membuat semua dokumen dianggap
restricted, sehingga user public mendapat kandidat kosong dan
`cosine_similarity` melempar ValueError (HTTP 500 di `/ask`).
"""

from types import SimpleNamespace

import numpy as np
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer

from onprem_ai.rag import acl, retrieval, store

CHUNKS = [
    {
        "id": "produk.md#0",
        "source": "produk.md",
        "heading": "PVC Board",
        "text": "PVC Board adalah papan PVC tahan air.",
    },
    {
        "id": "kebijakan_keamanan.md#0",
        "source": "kebijakan_keamanan.md",
        "heading": "Fase 0",
        "text": "Fase 0 melakukan enkripsi disk dengan FileVault.",
    },
]


class _Model:
    def encode(self, teks):
        return np.ones((len(teks), 4), dtype="float32")


@pytest.fixture
def siapkan(monkeypatch):
    vec = TfidfVectorizer()
    matrix = vec.fit_transform([c["heading"] + " " + c["text"] for c in CHUNKS])

    monkeypatch.setattr(
        retrieval,
        "_cache",
        {
            "chunks": CHUNKS,
            "embeddings": np.ones((len(CHUNKS), 4), dtype="float32"),
            "vectorizer": vec,
            "matrix": matrix,
        },
    )
    monkeypatch.setattr(retrieval, "_model", _Model())
    monkeypatch.setattr(acl, "set_tier_map", acl.set_tier_map)
    acl.set_tier_map({"produk.md": acl.PUBLIC, "kebijakan_keamanan.md": acl.RESTRICTED})

    def titik(ids, skor=0.5):
        return [
            SimpleNamespace(
                payload={"id": i, "source_file": i.split("#")[0]}, score=skor
            )
            for i in ids
        ]

    return titik


def test_user_public_tidak_menyentuh_chunk_restricted(siapkan, monkeypatch):
    monkeypatch.setattr(
        store, "cari", lambda *a, **k: siapkan(["produk.md#0"], skor=0.7)
    )
    hasil = retrieval.retrieve_qdrant("Apa itu PVC Board?", user_tier=acl.PUBLIC)
    assert [h["chunk"]["source"] for h in hasil] == ["produk.md"]
    assert hasil[0]["skor_embedding"] == pytest.approx(0.7)


def test_semua_kandidat_tersaring_tidak_crash(siapkan, monkeypatch):
    # Qdrant (salah konfigurasi / payload basi) mengembalikan chunk restricted
    # untuk user public. Filter ulang harus menghasilkan [] tanpa ValueError.
    monkeypatch.setattr(
        store, "cari", lambda *a, **k: siapkan(["kebijakan_keamanan.md#0"])
    )
    assert retrieval.retrieve_qdrant("Fase 0?", user_tier=acl.PUBLIC) == []


def test_user_restricted_mendapat_chunk_restricted(siapkan, monkeypatch):
    monkeypatch.setattr(
        store, "cari", lambda *a, **k: siapkan(["kebijakan_keamanan.md#0"])
    )
    hasil = retrieval.retrieve_qdrant("Fase 0?", user_tier=acl.RESTRICTED)
    assert [h["chunk"]["source"] for h in hasil] == ["kebijakan_keamanan.md"]


def test_id_tidak_ada_di_index_dilewati(siapkan, monkeypatch):
    # Qdrant basi bisa memuat id yang sudah tidak ada di index.joblib.
    monkeypatch.setattr(
        store,
        "cari",
        lambda *a, **k: [
            SimpleNamespace(
                payload={"id": "produk.md#999", "source_file": "produk.md"},
                score=0.9,
            )
        ],
    )
    assert retrieval.retrieve_qdrant("Apa itu PVC Board?", user_tier=acl.PUBLIC) == []
