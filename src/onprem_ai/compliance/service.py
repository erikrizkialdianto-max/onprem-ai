"""Orkestrasi pemeriksaan kepatuhan: aturan + ACL + evaluasi."""

from __future__ import annotations

from onprem_ai.compliance import rules as rules_mod
from onprem_ai.rag import acl


def aturan_terlihat(rules: list[dict], user_tier: str) -> list[dict]:
    """Saring aturan yang dokumen sumbernya boleh dilihat tier user.

    Fail-closed: aturan untuk dokumen yang belum terdaftar dianggap
    ``restricted`` sehingga tidak pernah dievaluasi untuk user publik.
    """
    boleh = set(acl.tier_terlihat(user_tier))
    return [r for r in rules if acl.tier_dokumen(r["source_file"]) in boleh]


def periksa(laporan: str, user_tier: str = acl.PUBLIC, rules=None) -> dict:
    """Jalankan pemeriksaan deterministik dan kembalikan temuan bersitasi."""
    semua = rules if rules is not None else rules_mod.muat_rules()
    dipakai = aturan_terlihat(semua, user_tier)
    temuan = rules_mod.evaluasi_laporan(laporan, dipakai)
    return {
        "user_tier": user_tier,
        "aturan_dipakai": [r["id"] for r in dipakai],
        "jumlah_aturan": len(dipakai),
        "temuan": temuan,
        "ringkasan": rules_mod.ringkas(temuan),
    }
