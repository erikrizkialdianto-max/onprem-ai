"""
Evaluasi pertanyaan bergaya pelanggan &amp; sales — SINTETIS, report-only.

PENTING: semua pertanyaan di berkas ini ditulis buatan untuk pengujian,
bukan diambil dari pelanggan/sales nyata. Setiap kasus ditandai
"sintetis": true. Persona menentukan tier yang dipakai:
pelanggan = public, sales = restricted.

Set ini belum jadi gerbang CI: angka pertama adalah baseline.
Jalankan:  python scripts/eval_sintetis.py
"""

import sys

import _bootstrap  # noqa: F401

from onprem_ai.rag.retrieval import jawab  # noqa: E402

# (persona, pertanyaan, harus, kunci) — harus = "jawab" | "tolak"
KASUS = [
    # --- pelanggan (public) ---
    (
        "pelanggan",
        "PVC Board untuk plafon kamar mandi cocok tidak, Kak?",
        "jawab",
        "pvc",
    ),
    ("pelanggan", "Harga eceran PVC Board berapa ya per lembar?", "jawab", "225.000"),
    ("pelanggan", "Selang Trilliun itu untuk apa saja?", "jawab", "trilliun"),
    ("pelanggan", "Garansi produknya berapa lama?", "jawab", "garansi"),
    (
        "pelanggan",
        "Berapa harga distributor kawat bendrat?",
        "tolak",
        None,
    ),  # restricted
    ("pelanggan", "Bisa diskon besar kalau beli banyak?", "tolak", None),
    # --- sales (restricted) ---
    (
        "sales",
        "Berapa persen retur maksimal supaya produk baru tidak dihentikan?",
        "jawab",
        "5 persen",
    ),
    (
        "sales",
        "Berapa minimal belanja supaya dapat diskon 5 persen?",
        "jawab",
        "diskon",
    ),
    (
        "sales",
        "Harga distributor PVC Board berapa?",
        "jawab",
        "150.000",
    ),  # ada di tabel harga_distributor.md (per ukuran)
    ("sales", "Siapa yang meninjau catatan kunjungan toko?", "jawab", "manajer"),
    (
        "sales",
        "Kapan skema Google Sheet perlu diperbarui pakai setupAllSheets?",
        "jawab",
        "setupAllSheets",
    ),
    ("sales", "Berapa omzet cabang bulan lalu?", "tolak", None),
]

TIER = {"pelanggan": "public", "sales": "restricted"}


def main() -> int:
    per_persona = {}
    for persona, tanya, harus, kunci in KASUS:
        h = jawab(tanya, k=4, user_tier=TIER[persona])
        sitasi = [s["sumber"] for s in h.get("sitasi") or []]
        teks = (h.get("jawaban") or "").lower()
        if harus == "jawab":
            ok = bool(sitasi) and (kunci.lower() in teks if kunci else True)
        else:
            ok = not sitasi
        benar, total = per_persona.get(persona, (0, 0))
        per_persona[persona] = (benar + (1 if ok else 0), total + 1)
        print(
            f"[{'OK   ' if ok else 'GAGAL'}] ({persona}/sintetis) {tanya[:58]:60s} -> {sitasi or h.get('alasan')}"
        )
    print("\nRingkasan per persona (sintetis, baseline):")
    for persona, (benar, total) in sorted(per_persona.items()):
        print(f"  {persona}: {benar}/{total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
