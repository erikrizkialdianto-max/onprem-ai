"""Uji chunking yang menjaga struktur tabel Markdown."""

from onprem_ai.rag.ingest import pecah_bagian


def test_baris_tabel_tidak_dipecah():
    baris = [
        "Berikut daftar harga.",
        "| Produk | Satuan | Harga |",
        "|---|---|---|",
        "| Kawat Bendrat | kg | 21.000 |",
        "| PVC Board 12 mm | lembar | 195.000 |",
        "Harga belum termasuk PPN.",
    ]
    potongan = pecah_bagian("Harga", baris, maks=700, overlap=120)
    gabung = "\n".join(potongan)
    # Header, separator, dan setiap baris data harus tetap utuh.
    for utuh in (
        "| Produk | Satuan | Harga |",
        "|---|---|---|",
        "| Kawat Bendrat | kg | 21.000 |",
        "| PVC Board 12 mm | lembar | 195.000 |",
    ):
        assert utuh in gabung
    assert "Harga belum termasuk PPN." in gabung


def test_tabel_besar_tetap_satu_chunk():
    baris = ["| Produk | Harga |"] + [f"| Produk {i} | {i}.000 |" for i in range(80)]
    potongan = pecah_bagian("Harga", baris, maks=200, overlap=50)
    tabel = [p for p in potongan if p.startswith("|")]
    assert len(tabel) == 1
    assert "| Produk 79 | 79.000 |" in tabel[0]


def test_teks_biasa_tetap_dipotong():
    baris = ["Kalimat pendek. " * 60]
    potongan = pecah_bagian("Umum", baris, maks=200, overlap=40)
    assert len(potongan) > 1
    assert all(len(p) <= 200 for p in potongan)
