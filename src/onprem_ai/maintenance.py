"""Perawatan data terjadwal: retensi audit yang aman dan terukur.

Pembersihan selalu dimulai dari mode hitung (``apply=False``). Penghapusan
hanya terjadi bila pemanggil secara eksplisit meminta ``apply=True``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from onprem_ai.db import connection


def batas_retensi(days: int, now: datetime | None = None) -> datetime:
    if days < 1:
        raise ValueError("retensi audit minimal 1 hari")
    acuan = now or datetime.now(UTC)
    if acuan.tzinfo is None:
        acuan = acuan.replace(tzinfo=UTC)
    return acuan - timedelta(days=days)


def bersihkan_audit(
    days: int,
    *,
    apply: bool = False,
    tenant_id: str | None = None,
    connect=None,
) -> dict:
    """Hitung atau hapus ``audit_event`` lebih lama dari retensi.

    ``tenant_id`` kosong berarti semua tenant; nilai eksplisit hanya
    membersihkan tenant tersebut.
    """
    cutoff = batas_retensi(days)
    connect = connect or connection.koneksi
    where = "ts < %s"
    params: list[object] = [cutoff]
    if tenant_id:
        where += " AND tenant_id = %s"
        params.append(tenant_id)

    with connect() as conn:
        row = conn.execute(
            f"SELECT count(*) AS jumlah FROM audit_event WHERE {where}", params
        ).fetchone()
        jumlah = int(row["jumlah"]) if row else 0
        terhapus = 0
        if apply and jumlah:
            cursor = conn.execute(f"DELETE FROM audit_event WHERE {where}", params)
            terhapus = int(getattr(cursor, "rowcount", 0) or 0)
    return {
        "batas": cutoff.isoformat(timespec="seconds"),
        "hari": days,
        "tenant_id": tenant_id,
        "kandidat": jumlah,
        "terhapus": terhapus,
        "diterapkan": bool(apply),
    }
