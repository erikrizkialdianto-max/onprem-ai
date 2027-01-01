"""
Ingest situs resmi Cakra (cakra-gkn.com, cakra-on.id) ke index OnPrem.

Hanya domain allowlist yang boleh diambil; redirect keluar allowlist
ditolak; ukuran respons dibatasi; HTML dibersihkan menjadi Markdown;
setiap halaman disimpan sebagai satu berkas .md di data/docs/web/
dengan header sumber (URL + waktu ambil) agar dapat ditelusuri.
"""

import html as html_lib
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from onprem_ai import settings
from onprem_ai.rag import acl

# Hanya domain resmi perusahaan yang boleh di-crawl.
ALLOWED_HOSTS = ("cakra-gkn.com", "www.cakra-gkn.com", "cakra-on.id", "www.cakra-on.id")
MAX_BYTES = 2_000_000
MAX_PAGES = 60
TIMEOUT = 20.0
USER_AGENT = "OnPremAI-CakraIngest/1.0 (+internal)"


def host_diizinkan(url: str) -> bool:
    return urlparse(url).hostname in ALLOWED_HOSTS


class _MarkdownExtractor(HTMLParser):
    """HTML -> Markdown kasar: heading, paragraf, daftar — tanpa skrip/style."""

    SKIP = {
        "script",
        "style",
        "noscript",
        "svg",
        "form",
        "button",
        "nav",
        "footer",
        "header",
        "aside",
    }
    BLOCK_END = {
        "p",
        "div",
        "section",
        "article",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.heading: int | None = None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif self.skip_depth == 0:
            if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self.heading = int(tag[1])
                self.parts.append("\n" + "#" * self.heading + " ")
            elif tag == "li":
                self.parts.append("\n- ")
            elif tag == "br":
                self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth > 0:
            self.skip_depth -= 1
        elif self.skip_depth == 0:
            if tag in self.BLOCK_END:
                self.parts.append("\n\n")
            if self.heading and tag == f"h{self.heading}":
                self.heading = None

    def handle_data(self, data):
        if self.skip_depth == 0:
            text = data.strip()
            if text:
                self.parts.append(text + " ")


# Baris sisa chrome situs (tombol/menu) yang bukan isi konten.
_BARIS_CHROME = {"HUBUNGI KAMI"}


def bersihkan_teks(teks: str) -> str:
    """Decode entitas HTML, buang baris metadata crawl dan chrome situs."""
    teks = html_lib.unescape(teks or "")
    baris_bersih = []
    for baris in teks.splitlines():
        polos = baris.strip()
        if re.match(r"^Sumber:\s*\S+", polos) or re.match(
            r"^Diambil:\s*\d{4}-\d{2}-\d{2}", polos
        ):
            continue
        if polos.upper() in _BARIS_CHROME:
            continue
        baris_bersih.append(baris)
    teks = "\n".join(baris_bersih)
    teks = re.sub(r"[ \t]+", " ", teks)
    teks = re.sub(r"\n{3,}", "\n\n", teks)
    return teks.strip()


def html_ke_markdown(html: str) -> str:
    parser = _MarkdownExtractor()
    parser.feed(html)
    return bersihkan_teks("".join(parser.parts))


def _slug(url: str) -> str:
    parsed = urlparse(url)
    path = (parsed.path or "/").strip("/")
    return re.sub(r"[^a-zA-Z0-9]+", "-", path or "beranda").strip("-") or "beranda"


def _tautan_dalam(html: str, base_url: str) -> list[str]:
    out = []
    for href in re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.I):
        full = urljoin(base_url, href)
        if host_diizinkan(full) and full.startswith("http"):
            out.append(full.split("#")[0])
    return out


def crawl_situs_resmi(
    out_dir: Path | None = None, seed_urls: list[str] | None = None
) -> dict:
    """Crawl dangkal dua domain resmi, simpan Markdown, kembalikan ringkasan."""
    seeds = seed_urls or ["https://cakra-gkn.com/", "https://cakra-on.id/"]
    target = out_dir or (settings.DOCS_DIR / "web")
    target.mkdir(parents=True, exist_ok=True)

    queue = [u for u in seeds if host_diizinkan(u)]
    seen: set[str] = set()
    tersimpan: list[str] = []
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}

    with httpx.Client(
        timeout=TIMEOUT, headers=headers, follow_redirects=True
    ) as client:
        while queue and len(seen) < MAX_PAGES:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            try:
                resp = client.get(url)
            except httpx.HTTPError as exc:
                print(f"[web-ingest] gagal {url}: {exc}")
                continue
            final_url = str(resp.url)
            if not host_diizinkan(final_url):
                print(
                    f"[web-ingest] redirect keluar allowlist ditolak: {url} -> {final_url}"
                )
                continue
            if resp.status_code != 200 or "html" not in resp.headers.get(
                "content-type", ""
            ):
                continue
            raw = resp.content[:MAX_BYTES]
            html = raw.decode(resp.encoding or "utf-8", errors="ignore")
            if len(html.strip()) < 200:
                continue
            md = html_ke_markdown(html)
            if len(md) < 200:
                continue
            judul_match = re.search(
                r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S
            )
            judul = (
                html_lib.unescape(re.sub(r"\s+", " ", judul_match.group(1))).strip()
                if judul_match
                else urlparse(url).netloc
            )
            nama = f"{urlparse(url).hostname.split('.')[0]}-{_slug(url)}.md"
            berkas = target / nama
            # Metadata crawl disimpan terpisah — BUKAN baris isi dokumen,
            # supaya tidak ikut terindeks dan tidak pernah tampil di jawaban.
            berkas.with_suffix(".meta.json").write_text(
                json.dumps(
                    {"url": final_url, "diambil": time.strftime("%Y-%m-%d %H:%M:%S")},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            berkas.write_text(f"# {judul}\n\n{md}\n", encoding="utf-8")
            tersimpan.append(str(berkas))
            for link in _tautan_dalam(html, final_url):
                if link not in seen and link not in queue:
                    queue.append(link)

    ringkasan = {"url_dikunjungi": len(seen), "berkas_tersimpan": tersimpan}
    print(
        f"[web-ingest] selesai: {ringkasan['url_dikunjungi']} URL, {len(tersimpan)} berkas -> {target}"
    )
    return ringkasan


def seed_metadata_web(out_dir: Path | None = None) -> int:
    """Daftarkan dokumen web hasil crawl ke tabel document (tier public)."""
    from onprem_ai.db import repository

    folder = out_dir or (settings.DOCS_DIR / "web")
    if not folder.is_dir():
        return 0
    count = 0
    for berkas in sorted(folder.glob("*.md")):
        repository.simpan_dokumen(
            str(berkas.relative_to(settings.DOCS_DIR)).replace("\\", "/"),
            berkas.stem.replace("-", " "),
            acl.PUBLIC,
            "tim-web-cakra",
            "internal",
        )
        count += 1
    return count
