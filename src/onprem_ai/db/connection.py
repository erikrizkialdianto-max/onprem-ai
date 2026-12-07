"""Koneksi PostgreSQL. Tidak ada koneksi global: satu koneksi per operasi."""

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from onprem_ai import settings


@contextmanager
def koneksi():
    if not settings.DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL belum diisi. Salin .env.example menjadi .env "
            "atau set environment variable DATABASE_URL."
        )
    with psycopg.connect(settings.DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


def sehat():
    """True kalau PostgreSQL bisa dijangkau. Tidak melempar exception."""
    try:
        with koneksi() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False
