"""
Aturan kepatuhan yang disepakati + evaluasi deterministik.

Aturan berada di ``data/compliance/rules.json`` (bisa dioverride lewat
``COMPLIANCE_RULES_PATH``). Setiap aturan harus ditinjau manusia sebelum
dipakai; repo ini sengaja tidak menebak aturan dari teks SOP.

Format satu aturan::

    {
      "id": "SOP-VISIT-02",
      "judul": "Status kunjungan",
      "source_file": "sop_kunjungan.md",
      "section": "Saat kunjungan",
      "severity": "high",
      "deskripsi": "Status wajib salah satu dari tiga nilai.",
      "wajib_ada": ["regex yang harus cocok"],
      "terlarang": ["regex yang tidak boleh muncul"],
      "pertanyaan": "opsional; dipakai untuk review manusia"
    }

``wajib_ada`` bersifat AND: semua pola harus cocok. ``terlarang`` bersifat OR:
satu pola yang muncul sudah cukup menjadi pelanggaran. Aturan tanpa pola
dikembalikan sebagai ``unclear`` supaya manusia yang memutuskan.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from onprem_ai import settings

SEVERITY_SAH = ("low", "medium", "high", "critical")
STATUS_SAH = ("compliant", "violation", "unclear")

_KUNCI_WAJIB = ("id", "source_file")
_KUNCI_POLA = ("wajib_ada", "terlarang")


def _path_default() -> Path:
    return Path(settings.COMPLIANCE_RULES_PATH)


def muat_rules(path=None) -> list[dict]:
    """Baca dan validasi aturan. File tidak ada berarti belum ada aturan."""
    p = Path(path) if path else _path_default()
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("rules.json harus berupa list aturan")
    terlihat = set()
    for i, rule in enumerate(data):
        validasi_rule(rule, i)
        if rule["id"] in terlihat:
            raise ValueError(f"id aturan duplikat: {rule['id']}")
        terlihat.add(rule["id"])
    return data


def validasi_rule(rule, indeks=0):
    """Pastikan aturan punya bentuk yang bisa dievaluasi. Fail-fast."""
    if not isinstance(rule, dict):
        raise ValueError(f"aturan #{indeks} harus berupa objek")
    for kunci in _KUNCI_WAJIB:
        nilai = rule.get(kunci)
        if not isinstance(nilai, str) or not nilai.strip():
            raise ValueError(f"aturan #{indeks}: '{kunci}' wajib diisi")
    severity = rule.get("severity", "medium")
    if severity not in SEVERITY_SAH:
        raise ValueError(
            f"aturan {rule['id']}: severity '{severity}' tidak dikenal "
            f"(pilihan: {', '.join(SEVERITY_SAH)})"
        )
    for kunci in _KUNCI_POLA:
        pola = rule.get(kunci) or []
        if not isinstance(pola, list):
            raise ValueError(f"aturan {rule['id']}: '{kunci}' harus list")
        for p in pola:
            if not isinstance(p, str) or not p:
                raise ValueError(f"aturan {rule['id']}: pola harus string")
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(
                    f"aturan {rule['id']}: regex tidak valid {p!r}: {exc}"
                ) from exc
    if not (rule.get("wajib_ada") or rule.get("terlarang") or rule.get("pertanyaan")):
        raise ValueError(
            f"aturan {rule['id']}: isi 'wajib_ada', 'terlarang', atau 'pertanyaan'"
        )


def _temuan(rule, status, bukti, alasan):
    return {
        "rule_id": rule["id"],
        "judul": rule.get("judul"),
        "status": status,
        "severity": rule.get("severity", "medium"),
        "source_file": rule.get("source_file"),
        "section_title": rule.get("section"),
        "evidence": (" | ".join(bukti)[:1000] or None) if bukti else None,
        "reason": alasan,
    }


def evaluasi_laporan(laporan: str, rules: list[dict]) -> list[dict]:
    """Evaluasi satu laporan terhadap aturan. Murni, tanpa DB atau model."""
    teks = (laporan or "").strip()
    temuan = []
    for rule in rules:
        wajib = rule.get("wajib_ada") or []
        larang = rule.get("terlarang") or []
        pertanyaan = (rule.get("pertanyaan") or "").strip()

        if not teks:
            temuan.append(
                _temuan(rule, "unclear", [], "laporan kosong; perlu review manusia")
            )
            continue

        if not wajib and not larang:
            alasan = "aturan belum punya pola yang bisa diperiksa; perlu review manusia"
            if pertanyaan:
                alasan = f"{alasan}; pertanyaan: {pertanyaan}"
            temuan.append(_temuan(rule, "unclear", [], alasan))
            continue

        alasan, bukti = [], []
        for pola in wajib:
            cocok = re.search(pola, teks, re.I)
            if not cocok:
                alasan.append(f"wajib ada tetapi tidak ditemukan: {pola}")
            else:
                bukti.append(cocok.group(0))
        for pola in larang:
            cocok = re.search(pola, teks, re.I)
            if cocok:
                alasan.append(f"terlarang tetapi ditemukan: {pola}")
                bukti.append(cocok.group(0))

        status = "violation" if alasan else "compliant"
        temuan.append(_temuan(rule, status, bukti, "; ".join(alasan) or None))
    return temuan


def ringkas(temuan: list[dict]) -> dict:
    """Hitung status temuan untuk ringkasan API."""
    hasil = {"total": len(temuan), "compliant": 0, "violation": 0, "unclear": 0}
    for t in temuan:
        status = t.get("status")
        if status in hasil:
            hasil[status] += 1
    return hasil
