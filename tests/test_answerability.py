"""Uji gerbang answerability untuk tipe durasi. Tanpa database/model."""

from onprem_ai.rag import answerability as a


def test_berapa_lama_dijawab_dengan_batas_kualitatif():
    # Subjek ("data") dan penanda batas ("sampai") ada di kalimat yang sama.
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


def test_durasi_berangka_dengan_subjek_diterima():
    # Perilaku baru: subjek "pengujian" muncul bersama angka durasi.
    konteks = "Pengujian produk dilakukan selama 90 hari."
    assert a.periksa("Berapa lama pengujian produk?", [konteks]) is None


def test_durasi_berangka_subjek_lain_ditolak():
    # Perilaku baru: "90 hari" milik uji lapangan, bukan garansi.
    konteks = "Setiap produk baru wajib melewati uji lapangan selama 90 hari."
    assert a.periksa("Berapa lama garansi produk?", [konteks]) is not None


def test_durasi_berangka_tanpa_subjek_spesifik_tetap_lolos():
    # Batas yang didokumentasikan: pertanyaan tanpa subjek kata benda masih
    # memakai bukti durasi berangka di konteks mana pun.
    konteks = "Uji lapangan dilakukan selama 90 hari."
    assert a.periksa("Berapa lama?", [konteks]) is None


def test_jebakan_uang_dan_orang_tetap_ditolak():
    assert a.periksa("Berapa omzet perusahaan tahun lalu?", ["Omzet bulan lalu naik."])
    assert a.periksa("Siapa pemilik saham perusahaan ini?", ["Staf mengunjungi toko."])


def test_uang_dengan_pemisah_ribuan_diterima():
    # Tanpa kata "rupiah": pemisah ribuan gaya Indonesia sudah cukup.
    konteks = "Harga toko untuk kemasan 4 kg adalah 138.000."
    assert a.periksa("Berapa harga cat 4 kg?", [konteks]) is None


def test_nama_orang_asli_diterima():
    konteks = "Pemegang saham perusahaan ini adalah Budi Santoso."
    assert a.periksa("Siapa pemilik saham perusahaan ini?", [konteks]) is None


def test_gelar_diikuti_nama_diterima():
    konteks = "Persetujuan diberikan oleh Bapak Budi."
    assert a.periksa("Siapa pemilik saham perusahaan ini?", [konteks]) is None
