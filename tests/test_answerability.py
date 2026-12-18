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


def test_durasi_subjek_beda_kalimat_ditolak():
    # "garansi" ada di chunk, tetapi angka durasinya milik retur. Bukti
    # durasi harus berada di segmen yang menyebut subjek yang ditanya.
    konteks = (
        "Retur diterima maksimal 7 hari sejak pembelian. "
        "Barang rusak dapat diproses sebagai klaim garansi."
    )
    assert a.periksa("Berapa lama klaim garansi diproses?", [konteks]) is not None


def test_durasi_subjek_satu_kalimat_diterima():
    konteks = "Klaim garansi diproses paling lama 14 hari kerja sejak laporan masuk."
    assert a.periksa("Berapa lama klaim garansi diproses?", [konteks]) is None


def test_tanggal_berlaku_butuh_tanggal_di_konteks():
    konteks = "Harga berlaku 1 Januari sampai 31 Maret 2027, belum termasuk PPN."
    assert a.periksa("Sampai kapan daftar harga berlaku?", [konteks]) is None


def test_tanggal_berlaku_tanpa_tanggal_ditolak():
    konteks = "Dokumen ini hanya untuk distributor terdaftar."
    alasan = a.periksa("Sampai kapan daftar harga berlaku?", [konteks])
    assert alasan is not None


def test_bukti_tersebar_antar_kalimat_ditolak_untuk_pertanyaan_umum():
    konteks = (
        "Keluarkan prospek dari pipeline aktif. "
        "Toko dapat ditinjau ulang setelah tiga bulan."
    )
    assert a.periksa("Berapa jumlah toko aktif saat ini?", [konteks]) is not None


def test_bukti_satu_kalimat_diterima_untuk_pertanyaan_umum():
    konteks = "Jumlah toko aktif dicatat di dashboard setiap minggu."
    assert a.periksa("Berapa jumlah toko aktif saat ini?", [konteks]) is None


def test_durasi_berangka_tanpa_subjek_spesifik_tetap_lolos():
    # Batas yang didokumentasikan: pertanyaan tanpa subjek kata benda masih
    # memakai bukti durasi berangka di konteks mana pun.
    konteks = "Uji lapangan dilakukan selama 90 hari."
    assert a.periksa("Berapa lama?", [konteks]) is None


def test_verifikasi_sitasi_menerima_angka_dari_chunk():
    konteks = [{"heading": "Harga", "text": "Harga distributor adalah Rp 138.000."}]
    assert a.verifikasi_sitasi("Harga adalah Rp 138000.", konteks) is None


def test_verifikasi_sitasi_menolak_angka_hasil_karangan():
    konteks = [{"heading": "Harga", "text": "Harga distributor adalah Rp 138.000."}]
    alasan = a.verifikasi_sitasi("Harga adalah Rp 250.000.", konteks)
    assert alasan is not None
    assert "250" in alasan or "250.000" in alasan


def test_verifikasi_sitasi_tanpa_konteks_ditolak():
    assert a.verifikasi_sitasi("Jawaban tanpa konteks.", []) is not None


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


def test_parafrase_percakapan_mengambil_data_diterima():
    konteks = "Jika data utama hilang, lakukan tarik data dari sumber utama."
    assert (
        a.periksa(
            "Kalau data utama hilang, bagaimana cara mengambilnya lagi?", [konteks]
        )
        is None
    )


def test_bahasa_percakapan_nolak_dan_cek_ulang_diterima():
    konteks = "Toko yang menolak penawaran dapat ditinjau ulang setelah tiga bulan."
    assert (
        a.periksa("Toko yang nolak ditawari, kapan boleh dicek lagi?", [konteks])
        is None
    )


def test_parafrase_backup_restore_diterima():
    konteks = "Backup wajib diuji restore sebulan sekali."
    assert (
        a.periksa("Seberapa sering backup perlu dicoba dipulihkan?", [konteks]) is None
    )


def test_parafrase_kilo_dan_potongan_diterima():
    konteks = "Minimal order kawat bendrat adalah 100 kg."
    assert (
        a.periksa(
            "Kalau pesan kawat bendrat ke distributor, minimal berapa kilo?",
            [konteks],
        )
        is None
    )
    konteks_diskon = "Diskon 5 persen untuk pembelian minimal 10 juta."
    assert (
        a.periksa(
            "Belanja distributor 10 juta dapat potongan berapa persen?",
            [konteks_diskon],
        )
        is None
    )


def test_ppn_dikenali_sebagai_pertanyaan_persentase():
    assert (
        a.jenis_jawaban("Berapa PPN yang belum termasuk dalam daftar harga?")
        == a.PERSEN
    )
    assert (
        a.periksa(
            "Berapa PPN yang belum termasuk dalam daftar harga distributor?",
            ["PPN sebesar 11 persen belum termasuk dalam harga distributor."],
        )
        is None
    )


def test_cakupan_umum_tidak_lolos_hanya_dengan_satu_kata_umum():
    konteks = "Harga distributor tetap berlaku sampai akhir bulan."
    alasan = a.periksa("Berapa jumlah karyawan tetap saat ini?", [konteks])
    assert alasan is not None
