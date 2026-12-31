"""Uji crawler situs resmi: allowlist, pembersihan HTML, dan penolakan host asing."""

from onprem_ai.rag.web_ingest import host_diizinkan, html_ke_markdown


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
