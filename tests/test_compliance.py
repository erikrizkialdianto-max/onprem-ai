"""Uji aturan kepatuhan dan pemilihan aturan per tier. Tanpa database."""

import json

import pytest

from onprem_ai.compliance import rules, service
from onprem_ai.rag import acl

ATURAN_CONTOH = [
    {
        "id": "T-01",
        "judul": "Wajib menyebut target",
        "source_file": "sop_kunjungan.md",
        "section": "Persiapan",
        "severity": "medium",
        "wajib_ada": ["(?:daftar\\s+toko|target\\s+kunjungan)"],
        "terlarang": [],
    },
    {
        "id": "T-02",
        "judul": "Dilarang kirim ke AI publik",
        "source_file": "kebijakan_keamanan.md",
        "section": "Larangan",
        "severity": "critical",
        "wajib_ada": [],
        "terlarang": ["(?:kirim|upload)[^.]{0,40}(?:ChatGPT|OpenAI)"],
    },
]


def test_laporan_memenuhi_semua_aturan():
    laporan = "Target kunjungan Toko Jaya. Status: Prospek."
    temuan = rules.evaluasi_laporan(laporan, ATURAN_CONTOH)
    assert [t["status"] for t in temuan] == ["compliant", "compliant"]
    assert temuan[0]["evidence"] is not None


def test_pola_wajib_yang_hilang_menjadi_pelanggaran():
    temuan = rules.evaluasi_laporan("Kunjungan biasa tanpa persiapan.", ATURAN_CONTOH)
    assert temuan[0]["status"] == "violation"
    assert "wajib ada" in temuan[0]["reason"]
    assert temuan[0]["severity"] == "medium"


def test_pola_terlarang_yang_muncul_menjadi_pelanggaran():
    laporan = "Saya kirim laporan ini ke ChatGPT supaya rapi."
    temuan = rules.evaluasi_laporan(laporan, ATURAN_CONTOH)
    assert temuan[1]["status"] == "violation"
    assert "terlarang" in temuan[1]["reason"]
    assert "ChatGPT" in temuan[1]["evidence"]


def test_aturan_tanpa_pola_menjadi_unclear():
    aturan = [
        {
            "id": "T-03",
            "source_file": "sop_kunjungan.md",
            "severity": "low",
            "pertanyaan": "Apakah foto diambil?",
        }
    ]
    temuan = rules.evaluasi_laporan("Laporan apa pun.", aturan)
    assert temuan[0]["status"] == "unclear"
    assert "review manusia" in temuan[0]["reason"]


def test_laporan_kosong_tidak_dianggap_lolos():
    temuan = rules.evaluasi_laporan("   ", ATURAN_CONTOH)
    assert all(t["status"] == "unclear" for t in temuan)


def test_ringkasan_menghitung_status():
    temuan = rules.evaluasi_laporan("Target kunjungan ada.", ATURAN_CONTOH)
    hasil = rules.ringkas(temuan)
    assert hasil == {"total": 2, "compliant": 2, "violation": 0, "unclear": 0}


def test_regex_tidak_valid_ditolak():
    aturan = [
        {
            "id": "T-04",
            "source_file": "sop_kunjungan.md",
            "wajib_ada": ["("],
        }
    ]
    with pytest.raises(ValueError, match="regex tidak valid"):
        rules.validasi_rule(aturan[0])


def test_muat_rules_dari_file(tmp_path):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps(ATURAN_CONTOH), encoding="utf-8")
    hasil = rules.muat_rules(p)
    assert [r["id"] for r in hasil] == ["T-01", "T-02"]


def test_file_rules_repo_valid():
    hasil = rules.muat_rules()
    assert hasil, "data/compliance/rules.json harus berisi aturan"
    ids = {r["id"] for r in hasil}
    assert {"SOP-VISIT-02", "SEC-01"} <= ids


def test_aturan_restricted_tidak_dipakai_user_public():
    asli = acl.tier_map()
    try:
        acl.set_tier_map(
            {"sop_kunjungan.md": acl.PUBLIC, "kebijakan_keamanan.md": acl.RESTRICTED}
        )
        hasil = service.periksa("Target kunjungan Toko Jaya.", "public", ATURAN_CONTOH)
        assert hasil["aturan_dipakai"] == ["T-01"]
    finally:
        acl.set_tier_map(asli)


def test_aturan_restricted_dipakai_user_restricted():
    asli = acl.tier_map()
    try:
        acl.set_tier_map(
            {"sop_kunjungan.md": acl.PUBLIC, "kebijakan_keamanan.md": acl.RESTRICTED}
        )
        hasil = service.periksa(
            "Target kunjungan Toko Jaya.", "restricted", ATURAN_CONTOH
        )
        assert hasil["aturan_dipakai"] == ["T-01", "T-02"]
    finally:
        acl.set_tier_map(asli)
