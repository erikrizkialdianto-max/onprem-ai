"""Mode generatif: prompt layanan JSON, riwayat, handover, fallback stabil.

Ollama dan retrieval dimonkeypatch — yang diuji adalah kontrak
jawab_llm/server, bukan kualitas model (itu urusan eval_generatif.py).
"""

import json

import pytest

from onprem_ai.rag import acl, answerability, generate


def _palsu(monkeypatch, jawaban_model):
    hasil = [
        {
            "skor": 0.9,
            "chunk": {
                "id": "produk.md#1",
                "source": "produk.md",
                "heading": "PVC Board",
                "text": "PVC Board plafon tahan air, retur maksimal 5 persen.",
            },
        }
    ]
    monkeypatch.setattr(generate, "retrieve", lambda *a, **k: hasil)
    monkeypatch.setattr(generate, "_layak", lambda *a, **k: True)
    monkeypatch.setattr(acl, "veto_akhir", lambda sumber, tier: None)
    monkeypatch.setattr(acl, "periksa_input", lambda teks: None)
    monkeypatch.setattr(acl, "redaksi", lambda teks: (teks, 0))
    monkeypatch.setattr(answerability, "periksa", lambda *a, **k: None)
    monkeypatch.setattr(answerability, "verifikasi_sitasi", lambda *a, **k: None)
    monkeypatch.setattr(generate.audit, "catat", lambda **k: None)
    muatan = {}

    def panggilan(prompt, num_predict=200, skema=None, **k):
        muatan["prompt"] = prompt
        muatan["skema"] = skema
        return {
            "response": json.dumps(jawaban_model),
            "prompt_eval_count": 10,
            "eval_count": 5,
        }

    monkeypatch.setattr(generate, "_panggil_ollama", panggilan)
    return muatan


def test_jawab_llm_prompt_layanan_dan_riwayat(monkeypatch):
    muatan = _palsu(
        monkeypatch,
        {
            "balasan": "Retur maksimal 5 persen, Kak.",
            "sumber": ["produk.md"],
            "handover": False,
            "alasan": "",
        },
    )
    hasil = generate.jawab_llm(
        "Berapa persen retur maksimalnya?",
        user_tier="public",
        riwayat=[{"peran": "pelanggan", "teks": "Produk plafon tahan air apa?"}],
    )
    assert hasil["ok"] and not hasil["ditolak"]
    assert "5 persen" in hasil["jawaban"]
    assert hasil["sitasi"][0]["sumber"] == "produk.md"
    assert muatan["skema"] == generate.SKEMA_LAYANAN
    assert "<konteks>" in muatan["prompt"] and "<riwayat>" in muatan["prompt"]
    assert "Produk plafon tahan air apa?" in muatan["prompt"]


def test_sapaan_murni_dibalas_tanpa_retrieval(monkeypatch):
    def gagal(*a, **k):
        raise AssertionError("retrieval tidak boleh dipanggil untuk sapaan murni")

    monkeypatch.setattr(generate, "retrieve", gagal)
    monkeypatch.setattr(acl, "periksa_input", lambda teks: None)
    monkeypatch.setattr(generate.audit, "catat", lambda **k: None)
    hasil = generate.jawab_llm("Halo kak", user_tier="public")
    assert hasil["ok"] and not hasil["ditolak"]
    assert hasil["jawaban"] == "Halo Kak, ada yang bisa kami bantu?"
    assert hasil["sitasi"] == []


def test_done_reason_length_retry_sekali_lebih_besar(monkeypatch):
    _palsu(
        monkeypatch,
        {
            "balasan": "Retur maksimal 5 persen, Kak.",
            "sumber": ["produk.md"],
            "handover": False,
            "alasan": "",
        },
    )
    panggilan = []

    def panggilan_berurutan(prompt, timeout=300, num_predict=200, skema=None):
        panggilan.append({"timeout": timeout, "num_predict": num_predict})
        if len(panggilan) == 1:
            return {
                "response": '{"balasan": "terpotong',
                "done_reason": "length",
                "eval_count": 700,
            }
        return {
            "response": json.dumps(
                {
                    "balasan": "Retur maksimal 5 persen, Kak.",
                    "sumber": ["produk.md"],
                    "handover": False,
                    "alasan": "",
                }
            ),
            "done_reason": "stop",
            "prompt_eval_count": 10,
            "eval_count": 42,
        }

    monkeypatch.setattr(generate, "_panggil_ollama", panggilan_berurutan)
    hasil = generate.jawab_llm("Berapa persen retur maksimalnya?", user_tier="public")
    assert hasil["ok"] and not hasil["ditolak"]
    assert hasil["done_reason"] == "stop"
    assert hasil["token"]["output"] == 42
    assert [p["num_predict"] for p in panggilan] == [700, 1400]
    assert [p["timeout"] for p in panggilan] == [600, 900]


def test_done_reason_length_sesudah_retry_lempar_error(monkeypatch):
    _palsu(
        monkeypatch,
        {"balasan": "x", "sumber": [], "handover": False, "alasan": ""},
    )
    panggilan = []

    def selalu_potong(prompt, timeout=300, num_predict=200, skema=None):
        panggilan.append(num_predict)
        return {
            "response": '{"balasan": "terpotong',
            "done_reason": "length",
            "eval_count": num_predict,
        }

    monkeypatch.setattr(generate, "_panggil_ollama", selalu_potong)
    try:
        generate.jawab_llm("Berapa persen retur maksimalnya?", user_tier="public")
    except RuntimeError as exc:
        assert "sesudah retry" in str(exc)
    else:
        raise AssertionError("seharusnya RuntimeError agar server membalas pesan aman")
    assert panggilan == [700, 1400]


def test_kurasi_kuat_jawaban_langsung_tanpa_llm(monkeypatch):
    def tidak_boleh_dipanggil(*a, **k):
        raise AssertionError("LLM/_layak tidak boleh dipanggil untuk entri kurasi kuat")

    hasil_kurasi = [
        {
            "skor": 0.458,
            "chunk": {
                "id": "default::tanya-jawab-syarat-agen.md#0",
                "source": "tanya-jawab-syarat-agen.md",
                "heading": "Apa syarat menjadi agen?",
                "text": (
                    "Syarat menjadi mitra agen: badan usaha yang terdaftar seperti PT atau CV; "
                    "jaringan toko atau outlet; gudang; armada distribusi; pengalaman FMCG; "
                    "memahami karakter pasar."
                ),
            },
        }
    ]
    monkeypatch.setattr(generate, "retrieve", lambda *a, **k: hasil_kurasi)
    monkeypatch.setattr(generate, "_layak", tidak_boleh_dipanggil)
    monkeypatch.setattr(generate, "_panggil_ollama", tidak_boleh_dipanggil)
    monkeypatch.setattr(acl, "veto_akhir", lambda sumber, tier: None)
    monkeypatch.setattr(acl, "periksa_input", lambda teks: None)
    monkeypatch.setattr(answerability, "periksa", lambda *a, **k: None)
    monkeypatch.setattr(generate.audit, "catat", lambda **k: None)

    hasil = generate.jawab_llm(
        "Apa saja syarat menjadi mitra agen Cakra Guna Karya Nusa?", user_tier="public"
    )
    assert hasil["mode"] == "kurasi"
    for butir in (
        "PT atau CV",
        "jaringan toko",
        "gudang",
        "armada",
        "FMCG",
        "karakter pasar",
    ):
        assert butir in hasil["jawaban"]
    assert hasil["token"] == {"prompt": 0, "output": 0}


def test_pertanyaan_mirip_tapi_beda_tidak_kena_kurasi(monkeypatch):
    # Kurasi ada di hasil, tetapi gerbang answerability menolak (entitas
    # pertanyaan tidak ada di teks kurasi) -> TIDAK boleh dibalas syarat agen.
    _palsu(
        monkeypatch,
        {"balasan": "x", "sumber": [], "handover": False, "alasan": ""},
    )
    hasil_kurasi = [
        {
            "skor": 0.458,
            "chunk": {
                "id": "default::tanya-jawab-syarat-agen.md#0",
                "source": "tanya-jawab-syarat-agen.md",
                "heading": "Apa syarat menjadi agen?",
                "text": "Syarat menjadi mitra agen: badan usaha terdaftar, gudang, armada.",
            },
        }
    ]
    monkeypatch.setattr(generate, "retrieve", lambda *a, **k: hasil_kurasi)
    monkeypatch.setattr(
        answerability, "periksa", lambda *a, **k: "kata kunci domain tidak ada"
    )
    hasil = generate.jawab_llm("syarat retur barang apa?", user_tier="public")
    assert hasil["ditolak"] is True
    assert hasil.get("mode") != "kurasi"
    assert "gudang" not in hasil["jawaban"]


def test_syarat_melamar_kerja_tidak_kena_kurasi(monkeypatch):
    _palsu(
        monkeypatch,
        {
            "balasan": "Maaf Kak, saya serahkan.",
            "sumber": [],
            "handover": True,
            "alasan": "lowongan",
        },
    )
    hasil_kurasi = [
        {
            "skor": 0.9,
            "chunk": {
                "id": "default::tanya-jawab-syarat-agen.md#0",
                "source": "tanya-jawab-syarat-agen.md",
                "heading": "Apa syarat menjadi agen?",
                "text": "Syarat menjadi mitra agen: badan usaha terdaftar, gudang, armada.",
            },
        }
    ]
    monkeypatch.setattr(generate, "retrieve", lambda *a, **k: hasil_kurasi)
    hasil = generate.jawab_llm("syarat melamar kerja di Cakra apa?", user_tier="public")
    assert hasil.get("mode") != "kurasi"
    assert "gudang" not in hasil["jawaban"]


def test_domain_lain_terfilter_topik_tanpa_model(monkeypatch):
    # Tanpa kata agen/mitra, chunk agen (kurasi) dikeluarkan dari konteks
    # oleh filter topik — hasilnya penolakan generik SEBELUM model dipanggil,
    # dan syarat agen tidak ikut bocor ke pertanyaan lain.
    _kurasi_terpasang(monkeypatch)

    def tidak_boleh(*a, **k):
        raise AssertionError("model tidak boleh dipanggil untuk pertanyaan ini")

    monkeypatch.setattr(generate, "_panggil_ollama", tidak_boleh)
    for tanya in (
        "syarat melamar kerja apa?",
        "syarat kredit barang bagaimana?",
        "cara jadi supplier bagaimana?",
        "syarat magang apa?",
    ):
        hasil = generate.jawab_llm(tanya, user_tier="public")
        assert hasil["ditolak"] is True, tanya
        assert hasil.get("mode") != "kurasi", tanya
        assert "gudang" not in hasil["jawaban"], tanya


def test_jawab_llm_handover(monkeypatch):
    _palsu(
        monkeypatch,
        {
            "balasan": "Maaf Kak, saya serahkan.",
            "sumber": [],
            "handover": True,
            "alasan": "harga nego",
        },
    )
    hasil = generate.jawab_llm("Bisa diskon besar?", user_tier="public")
    assert hasil["ditolak"] and hasil["handover"] is True
    assert hasil["sitasi"] == []
    # Teks balasan model dibuang; yang keluar teks serah standar.
    assert hasil["jawaban"] == generate.PESAN_HANDOVER


def test_jawab_llm_output_bukan_json_melempar_runtime(monkeypatch):
    _palsu(monkeypatch, {"balasan": "x", "sumber": [], "handover": False, "alasan": ""})
    monkeypatch.setattr(
        generate, "_panggil_ollama", lambda *a, **k: {"response": "bukan json"}
    )
    try:
        generate.jawab_llm("Halo?", user_tier="public")
    except RuntimeError as exc:
        assert "bukan JSON" in str(exc)
    else:
        raise AssertionError("seharusnya RuntimeError agar pemanggil fallback")


TEKS_KURASI = (
    "Syarat menjadi mitra agen: badan usaha yang terdaftar seperti PT atau CV; "
    "jaringan toko atau outlet; gudang; armada distribusi; pengalaman FMCG; "
    "memahami karakter pasar."
)
ENAM_SYARAT = (
    "PT atau CV",
    "jaringan toko",
    "gudang",
    "armada",
    "FMCG",
    "karakter pasar",
)


def _kurasi_terpasang(monkeypatch):
    _palsu(
        monkeypatch,
        {
            "balasan": "jawaban model generik",
            "sumber": [],
            "handover": False,
            "alasan": "",
        },
    )
    hasil_kurasi = [
        {
            "skor": 0.9,
            "chunk": {
                "id": "default::tanya-jawab-syarat-agen.md#0",
                "source": "tanya-jawab-syarat-agen.md",
                "heading": "Apa syarat menjadi agen?",
                "text": TEKS_KURASI,
            },
        }
    ]
    monkeypatch.setattr(generate, "retrieve", lambda *a, **k: hasil_kurasi)


def test_negatif_domain_lain_tidak_kena_kurasi(monkeypatch):
    _kurasi_terpasang(monkeypatch)
    # "komplain soal syarat agen" sengaja TIDAK di loop ini — lihat
    # test_komplain_soal_syarat_agen_xfail di bawah (keterbatasan diketahui).
    for tanya in (
        "syarat melamar kerja di Cakra apa?",
        "syarat retur barang apa?",
        "syarat kredit barang bagaimana?",
        "cara jadi supplier Cakra bagaimana?",
        "syarat magang di Cakra apa?",
    ):
        hasil = generate.jawab_llm(tanya, user_tier="public")
        assert hasil.get("mode") != "kurasi", tanya
        for butir in ENAM_SYARAT:
            assert butir.lower() not in hasil["jawaban"].lower(), (tanya, butir)


@pytest.mark.xfail(
    reason=(
        "KETERBATASAN DIKETAHUI: pertanyaan komplain yang menyebut agen "
        "saat ini dijawab jalan pintas kurasi (daftar syarat), padahal "
        "komplain wajib diteruskan ke manusia. Belum ada deteksi intent "
        "komplain di klasifikasi CakraInbox. WAJIB diselesaikan sebelum "
        "mode auto-reply diaktifkan; draf tetap butuh persetujuan manusia "
        "sehingga risikonya terbatas, tapi drafnya sendiri tidak nyambung."
    ),
    strict=True,
)
def test_komplain_soal_syarat_agen_xfail(monkeypatch):
    _kurasi_terpasang(monkeypatch)
    hasil = generate.jawab_llm("saya mau komplain soal syarat agen", user_tier="public")
    # Yang diharapkan: handover. Saat ini: mode kurasi (gagal — sesuai xfail).
    assert hasil.get("mode") != "kurasi"
    assert hasil.get("handover") is True


def test_positif_semua_varian_agen_kena_kurasi(monkeypatch):
    _kurasi_terpasang(monkeypatch)
    for tanya in (
        "Apa saja syarat menjadi mitra agen Cakra?",
        "Ketentuan untuk bisa jadi agen Cakra apa saja?",
        "Kriteria calon mitra agen PT Cakra?",
        "Cara menjadi agen Cakra bagaimana?",
    ):
        hasil = generate.jawab_llm(tanya, user_tier="public")
        assert hasil.get("mode") == "kurasi", tanya
        for butir in ENAM_SYARAT:
            assert butir in hasil["jawaban"], (tanya, butir)
