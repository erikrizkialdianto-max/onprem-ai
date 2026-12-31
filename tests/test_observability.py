"""Uji observability: formatter JSON dan ringkasan metrik. Tanpa DB."""

import json
import logging

from onprem_ai import observability


def test_formatter_json_satu_baris():
    record = logging.LogRecord(
        name="onprem.akses",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request",
        args=(),
        exc_info=None,
    )
    record.rute = "/ask"
    record.status = 200
    record.latensi_ms = 12.5
    record.metode = "POST"
    observability.request_id_var.set("uji-123")
    teks = observability.JsonFormatter().format(record)
    muatan = json.loads(teks)
    assert muatan["pesan"] == "request"
    assert muatan["request_id"] == "uji-123"
    assert muatan["rute"] == "/ask"
    assert muatan["latensi_ms"] == 12.5


def test_metrik_dan_ringkas():
    observability.catat_metrik("/uji", 200, 10.0)
    observability.catat_metrik("/uji", 500, 30.0)
    ringkasan = observability.ringkasan_metrik()
    assert ringkasan["total_request"] >= 2
    assert ringkasan["per_rute"]["/uji"]["latensi_ms_p50"] == 20.0
    assert ringkasan["per_rute"]["/uji"]["latensi_ms_p95"] >= 20.0


def test_request_id_dari_header_dibatasi():
    assert observability.buat_request_id("abc-1") == "abc-1"
    assert len(observability.buat_request_id("x" * 200)) == 16
    assert len(observability.buat_request_id(None)) == 16
