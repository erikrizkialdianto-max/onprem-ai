"""Mode generatif: prompt layanan JSON, riwayat, handover, fallback stabil.

Ollama dan retrieval dimonkeypatch — yang diuji adalah kontrak
jawab_llm/server, bukan kualitas model (itu urusan eval_generatif.py).
"""

import json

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
