"""
Rekonsiliasi tier dokumen: PostgreSQL (sumber kebenaran) vs payload Qdrant.

Latar belakang (README "Batasan terbuka" no. 9): perubahan tier lewat
`PATCH /documents/{sumber}/tier` adalah operasi dua langkah. PostgreSQL diubah
lebih dulu, lalu payload Qdrant. Bila langkah kedua gagal, API mengembalikan
503 dan jawaban tetap fail-closed lewat veto PostgreSQL, tetapi payload Qdrant
tetap basi sampai disinkronkan. Skrip ini menutup celah itu: ia membandingkan
keduanya dan, dengan `--fix`, menyinkronkan payload yang menyimpang.

Jalankan:
    python scripts/reconcile_tier.py            # laporan saja
    python scripts/reconcile_tier.py --fix      # sinkronkan drift tier
    python scripts/reconcile_tier.py --rebuild-index
                                                # bangun ulang Qdrant dari joblib
                                                # bila hash isi berbeda

Kode keluar:
    0  tidak ada drift
    1  drift tersisa (atau ditemukan saat mode laporan)
    2  konfigurasi/infrastruktur tidak siap

Catatan: skrip ini tidak mengubah PostgreSQL. Bila dokumen ada di Qdrant tetapi
tidak terdaftar di PostgreSQL, itu dilaporkan sebagai "tidak terdaftar" dan
tidak "diperbaiki" otomatis - keputusan tier harus lewat jalur admin.
"""

import argparse
import json
import sys
from collections import defaultdict

import _bootstrap  # noqa: F401

from onprem_ai import settings  # noqa: E402
from onprem_ai.db import repository  # noqa: E402
from onprem_ai.rag import store  # noqa: E402


def _payload_qdrant():
    """Kumpulkan source_file -> himpunan access_tier dan hash index."""
    c = store.klien()
    if not store.ada(store.KOLEKSI):
        raise RuntimeError(
            f"Koleksi '{store.KOLEKSI}' belum ada. Jalankan: "
            "python -m onprem_ai ingest --qdrant"
        )
    per_sumber = defaultdict(set)
    hash_terlihat = set()
    offset = None
    while True:
        titik, offset = c.scroll(
            collection_name=store.KOLEKSI,
            limit=256,
            offset=offset,
            with_payload=True,
        )
        for p in titik:
            data = p.payload or {}
            sumber = data.get("source_file")
            if not sumber:
                continue
            per_sumber[sumber].add(data.get("access_tier"))
            if data.get("index_hash"):
                hash_terlihat.add(data["index_hash"])
        if offset is None:
            break
    return dict(per_sumber), hash_terlihat


def _hash_joblib():
    import joblib

    if not settings.INDEX_PATH.exists():
        return None
    d = joblib.load(settings.INDEX_PATH)
    return store._hash_isi(d["chunks"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fix", action="store_true", help="sinkronkan payload Qdrant")
    parser.add_argument(
        "--rebuild-index",
        action="store_true",
        help="bangun ulang Qdrant dari index.joblib bila hash berbeda",
    )
    parser.add_argument("--tenant", default="default")
    parser.add_argument("--json", action="store_true", help="keluaran JSON")
    args = parser.parse_args()

    if not settings.DATABASE_URL:
        print("DATABASE_URL wajib diisi: tier otoritatif ada di PostgreSQL.")
        return 2

    try:
        harapan = repository.dokumen_tier(args.tenant)
        aktual, hash_qdrant = _payload_qdrant()
    except Exception as exc:  # noqa: BLE001
        print(f"Gagal membaca sumber: {exc}")
        return 2

    drift = {}
    hilang = []
    for sumber, tier in sorted(harapan.items()):
        if sumber not in aktual:
            hilang.append(sumber)
            continue
        tiers = {t for t in aktual[sumber] if t}
        if tiers != {tier}:
            drift[sumber] = {
                "harapan": tier,
                "qdrant": sorted(tiers),
            }

    asing = sorted(set(aktual) - set(harapan))
    hash_joblib = _hash_joblib()
    hash_basi = bool(hash_joblib and hash_qdrant and hash_joblib not in hash_qdrant)

    laporan = {
        "tenant": args.tenant,
        "dokumen_postgres": len(harapan),
        "dokumen_qdrant": len(aktual),
        "drift_tier": drift,
        "hilang_di_qdrant": hilang,
        "tidak_terdaftar_di_postgres": asing,
        "hash_joblib": hash_joblib,
        "hash_qdrant": sorted(hash_qdrant),
        "index_basi": hash_basi,
        "diterapkan": [],
        "gagal": [],
    }

    if args.fix and drift:
        for sumber, info in drift.items():
            try:
                jumlah = store.set_tier_dokumen(sumber, info["harapan"])
                laporan["diterapkan"].append(
                    {"sumber": sumber, "tier": info["harapan"], "titik": jumlah}
                )
            except Exception as exc:  # noqa: BLE001
                laporan["gagal"].append({"sumber": sumber, "error": str(exc)})

        # Verifikasi ulang, jangan percaya "sukses" buta.
        try:
            aktual_baru, _ = _payload_qdrant()
        except Exception as exc:  # noqa: BLE001
            laporan["gagal"].append({"sumber": "*", "error": str(exc)})
            aktual_baru = aktual
        sisa = {}
        for sumber, info in drift.items():
            tiers = {t for t in aktual_baru.get(sumber, set()) if t}
            if tiers != {info["harapan"]}:
                sisa[sumber] = {"harapan": info["harapan"], "qdrant": sorted(tiers)}
        laporan["drift_tier"] = sisa

    if args.rebuild_index and hash_basi:
        try:
            jumlah = store.bangun(paksa=True)
            laporan["diterapkan"].append({"rebuild_index": True, "titik": jumlah})
            hash_basi = False
            laporan["index_basi"] = False
            _, hash_qdrant = _payload_qdrant()
            laporan["hash_qdrant"] = sorted(hash_qdrant)
        except Exception as exc:  # noqa: BLE001
            laporan["gagal"].append({"sumber": "*", "error": f"rebuild: {exc}"})

    store.tutup()

    if args.json:
        print(json.dumps(laporan, indent=2, ensure_ascii=False))
    else:
        print("=" * 72)
        print("REKONSILIASI TIER: PostgreSQL vs Qdrant")
        print("=" * 72)
        print(f"Tenant            : {args.tenant}")
        print(f"Dokumen PostgreSQL: {laporan['dokumen_postgres']}")
        print(f"Dokumen Qdrant    : {laporan['dokumen_qdrant']}")
        print(f"Index basi        : {'ya' if laporan['index_basi'] else 'tidak'}")
        print()
        if drift:
            print("--- Drift tier ---")
            for sumber, info in sorted(drift.items()):
                print(
                    f"  {sumber:32s} PG={info['harapan']:10s} Qdrant={info['qdrant']}"
                )
        else:
            print("Tidak ada drift tier.")
        if hilang:
            print("\n--- Ada di PostgreSQL, tidak ada chunk di Qdrant ---")
            for sumber in hilang:
                print(f"  {sumber}")
        if asing:
            print(
                "\n--- Ada di Qdrant, tidak terdaftar di PostgreSQL (ditolak veto) ---"
            )
            for sumber in asing:
                print(f"  {sumber}")
        if laporan["diterapkan"]:
            print("\n--- Diterapkan ---")
            for item in laporan["diterapkan"]:
                print(f"  {item}")
        if laporan["gagal"]:
            print("\n--- Gagal ---")
            for item in laporan["gagal"]:
                print(f"  {item}")

        sisa = bool(laporan["drift_tier"] or laporan["gagal"] or laporan["index_basi"])
        if sisa and args.fix:
            print("\nMasih ada masalah. Periksa pesan di atas.")
        elif drift and not args.fix:
            print("\nJalankan dengan --fix untuk menyinkronkan payload Qdrant.")

    tersisa = bool(laporan["drift_tier"] or laporan["gagal"] or laporan["index_basi"])
    return 1 if tersisa else 0


if __name__ == "__main__":
    sys.exit(main())
