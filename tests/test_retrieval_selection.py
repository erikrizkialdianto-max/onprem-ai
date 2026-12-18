"""Uji pemilihan kandidat retrieval: pool diperdalam, jarak bukti, heading."""

from onprem_ai.rag import acl, retrieval


def _hit(skor, teks, heading="Umum", sumber="uji.md"):
    return {
        "skor": skor,
        "chunk": {
            "id": f"{sumber}#{abs(hash(teks)) % 99999}",
            "source": sumber,
            "heading": heading,
            "text": teks,
        },
    }


def test_hangatkan_memuat_index_dan_model(monkeypatch):
    panggilan = []
    monkeypatch.setattr(retrieval, "_muat", lambda: panggilan.append("index") or {})
    monkeypatch.setattr(
        retrieval, "_muat_model", lambda: panggilan.append("model") or object()
    )
    assert retrieval.hangatkan() is True
    assert panggilan == ["index", "model"]


def test_pool_diperdalam_bila_top3_tidak_lolos(monkeypatch):
    """Chunk benar di peringkat 4 tetap dipakai setelah top-3 gagal gerbang."""
    pertanyaan = "Sampai kapan daftar harga distributor berlaku?"
    hits = [
        _hit(0.9, "Dokumen ini hanya untuk distributor terdaftar."),
        _hit(0.8, "Harga distributor tidak berlaku untuk retur."),
        _hit(0.7, "Distributor terdaftar mendapat tempo pembayaran 30 hari."),
        _hit(
            0.6,
            "Harga distributor berlaku 1 Januari sampai 31 Maret 2027.",
            heading="Tabel harga distributor",
        ),
    ]
    monkeypatch.setattr(
        retrieval, "retrieve", lambda p, kk, tier, tenant="default": hits
    )
    hasil = retrieval.jawab(
        pertanyaan, k=4, backend="numpy", user_tier=acl.TANPA_ACL_EVAL
    )
    assert hasil["sitasi"], hasil
    assert "31 Maret 2027" in hasil["jawaban"]


def test_pool_tetap_menolak_bila_tidak_ada_yang_lolos(monkeypatch):
    pertanyaan = "Sampai kapan daftar harga distributor berlaku?"
    hits = [
        _hit(0.9, "Dokumen ini hanya untuk distributor terdaftar."),
        _hit(0.8, "Harga distributor tidak berlaku untuk retur."),
        _hit(0.7, "Distributor terdaftar mendapat tempo pembayaran 30 hari."),
        _hit(0.6, "Harga toko diatur dalam dokumen terpisah."),
    ]
    monkeypatch.setattr(
        retrieval, "retrieve", lambda p, kk, tier, tenant="default": hits
    )
    hasil = retrieval.jawab(
        pertanyaan, k=4, backend="numpy", user_tier=acl.TANPA_ACL_EVAL
    )
    assert not hasil["sitasi"]


def test_pilih_kandidat_durasi_memilih_bukti_terdekat_ke_subjek():
    pertanyaan = "Berapa lama klaim garansi diproses?"
    jauh = _hit(
        0.9,
        "Setelah lewat 7 hari, barang hanya dapat diproses sebagai klaim garansi.",
    )
    dekat = _hit(0.85, "Klaim garansi diproses maksimal 14 hari kerja.")
    terpilih = retrieval._pilih_kandidat(pertanyaan, [jauh, dekat])
    assert terpilih is dekat


def test_pilih_kandidat_daftar_memakai_heading():
    pertanyaan = "Apa saja pengujian wajib pada Fase 6?"
    salah = _hit(
        0.9,
        "Segmentasi jaringan, enkripsi disk, dan autentikasi.",
        heading="Fase 0 - Baseline",
    )
    benar = _hit(
        0.85,
        "Pengujian wajib mencakup prompt injection, cross-tier retrieval.",
        heading="Fase 6 - Pengujian wajib",
    )
    terpilih = retrieval._pilih_kandidat(pertanyaan, [salah, benar])
    assert terpilih is benar
