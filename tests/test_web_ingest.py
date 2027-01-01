"""Uji crawler situs resmi: allowlist, pembersihan HTML, dan penolakan host asing."""

from onprem_ai.rag.ingest import bagian_markdown, bersihkan_teks_sumber
from onprem_ai.rag.web_ingest import bersihkan_teks, host_diizinkan, html_ke_markdown


def test_host_diizinkan_hanya_domain_resmi():
    assert host_diizinkan("https://cakra-gkn.com/produk")
    assert host_diizinkan("https://www.cakra-on.id/artikel")
    assert not host_diizinkan("https://evil.example/phishing")
    assert not host_diizinkan("https://cakra-gkn.com.evil.example/phishing")
    assert not host_diizinkan("https://google.com/search")


def test_html_ke_markdown_membersihkan_skrrip_dan_heading():
    html = """
    <html><head><title>Judul</title><script>alert(1)</script>
    <style>.x{}</style></head>
    <body><h2>Syarat Agen</h2><p>KTP dan foto lokasi usaha.</p>
    <ul><li>ON Bold</li><li>Cakra Royal</li></ul>
    <script>jahat()</script></body></html>
    """
    md = html_ke_markdown(html)
    assert "## Syarat Agen" in md
    assert "KTP dan foto lokasi usaha." in md
    assert "- ON Bold" in md
    assert "alert(1)" not in md
    assert "jahat()" not in md


def test_html_ke_markdown_buang_header_aside_dan_tombol():
    html = """
    <html><body>
    <header><p>Beranda Produk Kontak HUBUNGI KAMI</p></header>
    <aside><p>Menu samping</p></aside>
    <main><h2>Tanya Produk &amp; Kerjasama</h2><p>Isi jawaban.</p>
    <button>Hubungi Kami</button></main>
    </body></html>
    """
    md = html_ke_markdown(html)
    assert "Beranda" not in md
    assert "Menu samping" not in md
    assert "Tanya Produk & Kerjasama" in md
    assert "&amp;" not in md


def test_bersihkan_teks_buang_sumber_diambil_dan_chrome():
    kotor = "# Judul\n\nSumber: https://cakra-on.id/faq/\nDiambil: 2026-12-31 14:32:53\n\nHUBUNGI KAMI\n\nIsi &amp; jawaban.\n"
    bersih = bersihkan_teks(kotor)
    assert "Sumber:" not in bersih
    assert "Diambil:" not in bersih
    assert "HUBUNGI KAMI" not in bersih
    assert "Isi & jawaban." in bersih
    # Pembersih tahap index berperilaku sama pada korpus lama.
    bersih_index = bersihkan_teks_sumber(kotor)
    assert "Sumber:" not in bersih_index
    assert "Diambil:" not in bersih_index
    assert "HUBUNGI KAMI" not in bersih_index
    assert "Isi & jawaban." in bersih_index


def test_bagian_pendek_digabung_ke_berikutnya():
    teks = "# Judul Halaman\n\nSeptember 18, 2026 admin\n\n## Syarat Agen\n\n" + (
        "Isi syarat lengkap. " * 8
    )
    bagian = bagian_markdown(teks)
    assert len(bagian) == 1
    judul, baris = bagian[0]
    assert judul == "Syarat Agen"
    gabungan = "\n".join(baris)
    assert "Judul Halaman" in gabungan or "September 18, 2026" in gabungan
    assert "Isi syarat lengkap" in gabungan


def test_fallback_pesan_aman_tidak_memuat_teks_chunk():
    from onprem_ai.api.server import PESAN_FALLBACK_AMAN, _pesan_aman_fallback

    hasil = _pesan_aman_fallback(
        "RuntimeError: output model bukan JSON", "restricted", 12.3
    )
    assert hasil["fallback"] == "pesan-aman"
    assert hasil["jawaban"] == PESAN_FALLBACK_AMAN
    assert hasil["sitasi"] == []
    assert hasil["handover"] is True
    assert "chunk" not in hasil["jawaban"].lower()
