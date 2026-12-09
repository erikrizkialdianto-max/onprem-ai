"""Uji gerbang answerability untuk tipe durasi. Tanpa database/model."""

from onprem_ai.rag import answerability as a


def test_berapa_lama_dijawab_dengan_batas_kualitatif():
    konteks = "Data lokal di browser bertahan sampai cache dibersihkan."
    assert a.periksa("Berapa lama data lokal di browser bertahan?", [konteks]) is None


def test_berapa_lama_ditolak_tanpa_bukti_durasi():
    konteks = "Garansi tidak diatur dalam dokumen ini."
    alasan = a.periksa("Berapa lama garansi produk?", [konteks])
    assert alasan is not None
    assert "durasi" in alasan


def test_penanda_sampai_tentang_hal_lain_tidak_dianggap_menjawab():
    konteks = "Fase 3 sampai 5 membahas agent dan otomasi."
    assert a.periksa("Berapa lama garansi produk?", [konteks]) is not None


def test_durasi_berangka_tetap_diterima():
    konteks = "Uji lapangan dilakukan selama 90 hari."
    assert a.periksa("Berapa lama pengujian produk?", [konteks]) is None


def test_durasi_berangka_tanpa_subjek_tetap_lolos():
    # Batas yang didokumentasikan: angka durasi lain di konteks masih lolos.
    konteks = "Setiap produk baru wajib melewati uji lapangan selama 90 hari."
    assert a.periksa("Berapa lama garansi produk?", [konteks]) is None


def test_jebakan_uang_dan_orang_tetap_ditolak():
    assert a.periksa("Berapa omzet perusahaan tahun lalu?", ["Omzet bulan lalu naik."])
    assert a.periksa("Siapa pemilik saham perusahaan ini?", ["Staf mengunjungi toko."])
