"""Penjaga: password bawaan lama tidak boleh kembali ke repo.

Literal aslinya sengaja tidak ditulis di berkas ini — yang disimpan hanya
hash SHA-256-nya, lalu setiap token di src/scripts/.github dicocokkan.
Password lama tetap ada di riwayat Git dan wajib dirotasi di server mana
pun akun demo lama pernah dibuat.
"""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HASH_PASSWORD_LAMA = {
    "fe67674e9c78f6740cfdbab790e217163f1ccfb16169bb81d3e9ef7d25eb3820",
    "ee6f177ad0e8b2e8a2be0a491dfc6102dd2f7d07bb3f5534ab481a2ebb2d4c67",
    "80489e9a2fadacce91b61fea155e9a269268ad350282558364d5e3e9405e3d32",
}

_TOKEN = re.compile(r"[^\s\"',;:()\[\]{}<>]+")


def _token_di(path: Path):
    try:
        teks = path.read_text(encoding="utf-8", errors="ignore")
    except (IsADirectoryError, FileNotFoundError):
        return
    yield from _TOKEN.findall(teks)


def test_tidak_ada_password_bawaan_lama():
    akar_cek = [ROOT / "src", ROOT / "scripts", ROOT / ".github"]
    berkas = [p for a in akar_cek for p in a.rglob("*") if p.is_file()]
    assert berkas, "tidak ada berkas yang diperiksa — path tes berubah?"
    bocor = []
    for p in berkas:
        for tok in _token_di(p) or []:
            if hashlib.sha256(tok.encode()).hexdigest() in HASH_PASSWORD_LAMA:
                bocor.append(f"{p.relative_to(ROOT)}: token cocok hash password lama")
    assert not bocor, "password bawaan lama ditemukan:\n" + "\n".join(bocor)
