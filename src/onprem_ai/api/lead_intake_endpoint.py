"""Lead intake endpoint code to be inserted into server.py.

This endpoint handles lead classification and action generation.
"""

from fastapi import APIRouter, Body, Depends, HTTPException

from onprem_ai.auth import pengguna_sekarang
from onprem_ai.nlp import model as nlp
from onprem_ai.outbound import outbound
from onprem_ai.db.repository import repository

@app.post("/leads/intake")
def intake_lead(
    teks: str = Body(...),
    user=Depends(pengguna_sekarang),
):
    """Intake lead: klasifikasi, buat aksi, tampilkan draft balasan + slot + quote.

    Alur:
    1. Klasifikasi teks ke 5 label (closing/follow_up/harga/kompetitor/tidak_minat)
    2. Buat action_request dengan action_type sesuai label
    3. Kembalikan detail aksi (status pending) beserta artefak yang bisa dibuat
    """
    # 1. Klasifikasi
    from onprem_ai.nlp import model as nlp
    klasifikasi = nlp.klasifikasi(teks)
    label = klasifikasi.get("label", "follow_up")

    # 2. Validasi payload berdasarkan label
    payload_map = {
        "closing": {"target_id": "lead-closer", "contoh": "Tutup jualan"},
        "follow_up": {"target_id": "lead-follow", "contoh": "Follow-up dalam 3 hari"},
        "harga": {
            "action_type": "buat_penawaran",
            "payload": {
                "pelanggan": {"nama": "Pelanggan Baru", "kontak": "0812"},
                "items": [{"nama": "Produk Umum", "qty": 1, "harga": 100000}],
            },
            "contoh": "Penawaran produk",
        },
        "kompetitor": {"target_id": "lead-competitor", "contoh": "Analisis kompetitor"},
        "tidak_minat": {"target_id": "lead-disengaged", "contoh": "Tidak minat"},
    }

    payload_info = payload_map.get(label, payload_map["follow_up"])
    action_type = payload_info.get("action_type", "follow_up")
    default_payload = payload_info.get("payload", {})
    contoh = payload_info.get("contoh", "Tindak lanjut")

    # 3. Pastikan payload valid untuk outbound tipe
    if outbound.perlu_eksekusi(action_type) and not default_payload:
        raise HTTPException(
            status_code=400,
            detail=f"Payload wajib untuk aksi {action_type}. Kirim payload lengkap.",
        )

    # 4. Buat action_request
    aksi = repository.buat_action_request(
        user["email"], action_type, default_payload, f"Lead intake: {label}"
    )

    return {
        "ok": True,
        "klasifikasi": label,
        "aksi": {**aksi, "payload": default_payload},
        "contoh": contoh,
        "catatan": f"Lead diklasifikasikan sebagai '{label}'. Aksi berstatus pending; admin lain harus menyetujui sebelum PDF/jadwal dibuat.",
    }
