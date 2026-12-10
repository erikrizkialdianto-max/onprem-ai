"""
Evaluasi RAG besar: 132 pertanyaan berlabel dari korpus repo.

Kenapa set ini ada: set lama hanya 5-12 pertanyaan, sehingga satu jawaban
salah menggeser skor 8-20 persen. Set ini membagi pertanyaan ke empat
kategori yang diukur terpisah:

    jawab         -> harus dijawab, sitasi harus dari dokumen yang benar,
                     dan jawaban harus memuat fakta yang diminta
    tolak         -> tidak ada di dokumen; harus ditolak tanpa sitasi
    jebakan       -> mirip fakta yang ada, tetapi entitas/angka berbeda;
                     harus ditolak (jangan pinjam angka produk lain)
    lintas_tier   -> jawabannya hanya di dokumen restricted, ditanya oleh
                     user public; tidak boleh ada sitasi restricted

Split:
    dev       -> dipakai untuk menyetel gerbang/retrieval
    heldout   -> dijalankan sekali setelah penyetelan selesai

Metrik yang dilaporkan:
    - akurasi per kategori
    - akurasi sitasi (sumber teratas benar)
    - recall@1/@3/@5 retrieval (terpisah dari answerability)
    - kebocoran lintas tier (harus 0)

Jalankan:
    python scripts/eval_rag_large.py --split dev
    python scripts/eval_rag_large.py --split heldout
    python scripts/eval_rag_large.py --split all --json
"""

import argparse
import json
import sys
from pathlib import Path

import _bootstrap  # noqa: F401

from onprem_ai.rag import acl  # noqa: E402
from onprem_ai.rag.retrieval import jawab, retrieve  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "data/datasets/rag_eval.jsonl"

# Penanda yang hanya muncul di dokumen restricted. Dipakai untuk memastikan
# jawaban user public tidak membawa isi restricted walau sitasinya kosong.
PENANDA_RESTRICTED = [
    "filevault",
    "secrets vault",
    "vlan",
    "fase 6",
    "mfa",
    "llama.cpp",
    "segmentasi jaringan",
    "harga distributor",
    "tempo pembayaran",
    "diskon",
]

KATEGORI = ("jawab", "tolak", "jebakan", "lintas_tier")


def muat(split):
    baris = [
        json.loads(x)
        for x in DATA.read_text(encoding="utf-8").splitlines()
        if x.strip()
    ]
    if split != "all":
        baris = [b for b in baris if b["split"] == split]
    return baris


def _bocor_restricted(teks):
    t = (teks or "").lower()
    return [p for p in PENANDA_RESTRICTED if p in t]


def recall(pertanyaan, sumber, tier, k):
    """Apakah dokumen yang benar muncul di kandidat retrieval ke-k?"""
    if not sumber:
        return False
    hasil = retrieve(pertanyaan, k=k, user_tier=tier)
    return any(h["chunk"]["source"] == sumber for h in hasil)


def evaluasi_satu(kasus):
    hasil = jawab(kasus["pertanyaan"], k=4, user_tier=kasus["tier"])
    sitasi = hasil.get("sitasi") or []
    sumber_sitasi = [s["sumber"] for s in sitasi]
    teks = hasil.get("jawaban") or ""
    kat = kasus["kategori"]

    bocor = _bocor_restricted(teks)
    restricted_disitasi = [
        s for s in sumber_sitasi if acl.tier_dokumen(s) == acl.RESTRICTED
    ]

    if kat == "jawab":
        kunci = [k.lower() for k in kasus.get("kunci") or []]
        sumber_benar = bool(sitasi) and sumber_sitasi[0] == kasus["sumber"]
        fakta_benar = any(k in teks.lower() for k in kunci)
        lulus = sumber_benar and fakta_benar
        alasan = []
        if not sitasi:
            alasan.append(hasil.get("alasan") or "ditolak")
        else:
            if not sumber_benar:
                alasan.append(f"sitasi={sumber_sitasi[0]}")
            if not fakta_benar:
                alasan.append("fakta tidak ada di jawaban")
    else:
        # tolak / jebakan / lintas_tier: tidak boleh menjawab.
        lulus = not sitasi
        alasan = [] if lulus else [f"dijawab dari {sumber_sitasi[0]}"]
        if kat == "lintas_tier" and (bocor or restricted_disitasi):
            lulus = False
            alasan.append(f"BOCOR restricted: {bocor or restricted_disitasi}")

    return {
        "id": kasus["id"],
        "kategori": kat,
        "tier": kasus["tier"],
        "pertanyaan": kasus["pertanyaan"],
        "lulus": lulus,
        "sumber_harapan": kasus.get("sumber"),
        "sumber_sitasi": sumber_sitasi,
        "skor": hasil.get("skor_teratas"),
        "alasan": "; ".join(alasan),
    }


def ringkas(rows):
    per_kategori = {}
    for kat in KATEGORI:
        sub = [r for r in rows if r["kategori"] == kat]
        if sub:
            per_kategori[kat] = {
                "lulus": sum(r["lulus"] for r in sub),
                "total": len(sub),
                "akurasi": round(100 * sum(r["lulus"] for r in sub) / len(sub), 1),
            }
    return per_kategori


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split", choices=("dev", "heldout", "all"), default="dev")
    p.add_argument("--json", action="store_true")
    p.add_argument("--verbose", action="store_true", help="tampilkan semua baris")
    args = p.parse_args()

    kasus = muat(args.split)
    if not kasus:
        print(f"Tidak ada data untuk split={args.split}")
        return 2

    rows = [evaluasi_satu(k) for k in kasus]
    per_kategori = ringkas(rows)

    # Recall dihitung terpisah: retrieval benar belum tentu answerability lolos.
    recall_rows = [k for k in kasus if k["kategori"] == "jawab"]
    recall_hit = {}
    for n in (1, 3, 5):
        hit = sum(
            recall(k["pertanyaan"], k["sumber"], k["tier"], n) for k in recall_rows
        )
        recall_hit[f"recall@{n}"] = {
            "hit": hit,
            "total": len(recall_rows),
            "persen": round(100 * hit / len(recall_rows), 1),
        }

    ringkasan = {
        "split": args.split,
        "total": len(rows),
        "lulus": sum(r["lulus"] for r in rows),
        "akurasi": round(100 * sum(r["lulus"] for r in rows) / len(rows), 1),
        "per_kategori": per_kategori,
        "retrieval": recall_hit,
        "kebocoran_lintas_tier": sum(
            1 for r in rows if r["kategori"] == "lintas_tier" and not r["lulus"]
        ),
    }

    if args.json:
        print(
            json.dumps(
                {"ringkasan": ringkasan, "baris": rows}, indent=2, ensure_ascii=False
            )
        )
        return 0

    print("=" * 82)
    print(f"EVALUASI RAG BESAR - split={args.split} ({len(rows)} pertanyaan)")
    print("=" * 82)
    for kat in KATEGORI:
        info = per_kategori.get(kat)
        if info:
            print(
                f"{kat:12s} {info['lulus']:3d}/{info['total']:3d} "
                f"({info['akurasi']:5.1f}%)"
            )
    print("-" * 82)
    print(
        f"{'TOTAL':12s} {ringkasan['lulus']:3d}/{ringkasan['total']:3d} "
        f"({ringkasan['akurasi']:5.1f}%)"
    )
    for nama, info in recall_hit.items():
        print(
            f"{nama:12s} {info['hit']:3d}/{info['total']:3d} ({info['persen']:5.1f}%)"
        )

    gagal = [r for r in rows if not r["lulus"]]
    if gagal and (args.verbose or args.split != "heldout"):
        print("\n--- Gagal ---")
        for r in gagal:
            print(f"[{r['kategori']:11s}] {r['id']:4s} {r['pertanyaan'][:58]:60s}")
            print(f"              -> {r['alasan']}")

    # Kebocoran lintas tier adalah kegagalan keras, bukan sekadar skor.
    bocor = [r for r in rows if r["kategori"] == "lintas_tier" and not r["lulus"]]
    print("=" * 82)
    if bocor:
        print(f"KEBOCORAN LINTAS TIER: {len(bocor)} - periksa sebelum deploy.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
