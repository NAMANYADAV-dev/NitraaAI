"""
test_errors.py  -  tests for clean errors and clean logs (core/errors.py).

WHAT IT CHECKS:
    1. A crash inside a tool gives a calm JSON 500 with an error id, which
       the website can read (CORS header present).
    2. The log line has the same id, the error TYPE and the place in OUR
       code - but never the error's message (it may hold photo data).
    3. A request in the wrong shape gets one plain sentence, without
       repeating back what was sent.
    4. After a crash, the analysis slot is free again.
    Run with:   uv run pytest
"""

import logging
import re

from app.api.routes import analyze as analyze_route
from app.core import analysis_gate
from app.core.errors import SHAPE_MESSAGE, safe_summary

SECRET = "GPS 28.6139 77.2090 from the photo of Jane Doe"
ORIGIN = "http://localhost:3000"


def crash(_data):
    raise ValueError(SECRET)


def test_crash_gives_a_clean_500_and_a_clean_log(client, png_bytes, monkeypatch, caplog):
    monkeypatch.setattr(analyze_route, "analyze_noise", crash)
    with caplog.at_level(logging.ERROR, logger="uvicorn.error"):
        response = client.post(
            "/api/analyze", files={"file": ("a.png", png_bytes, "image/png")}, headers={"Origin": ORIGIN},
        )

    assert response.status_code == 500
    detail = response.json()["detail"]
    assert "Something went wrong" in detail
    assert SECRET not in response.text and "ValueError" not in response.text and "Traceback" not in response.text
    assert response.headers["access-control-allow-origin"] == ORIGIN        # the website can show it

    error_id = re.search(r"error id ([0-9a-f]{8})", detail).group(1)
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert error_id in logged
    assert "ValueError" in logged
    assert "app/api/routes/analyze.py" in logged                           # where, in our code
    assert SECRET not in logged and "28.61" not in logged                   # never the message
    assert all(record.exc_info is None for record in caplog.records)       # no full traceback either

    assert analysis_gate.gate.free_slots == analysis_gate.get_settings().max_concurrent_analyses


def test_wrong_shape_gets_a_plain_sentence(client):
    missing = client.post("/api/analyze")
    assert missing.status_code == 422
    assert missing.json() == {"detail": SHAPE_MESSAGE}

    wrong_field = client.post("/api/analyze", data={"file": SECRET})       # text, not a file
    assert wrong_field.status_code == 422
    assert SECRET not in wrong_field.text


def test_expected_errors_are_unchanged(client):
    response = client.post("/api/analyze", files={"file": ("a.png", b"", "image/png")})
    assert response.status_code == 400
    assert response.json()["detail"] == "The uploaded file is empty."


def test_safe_summary_keeps_only_our_code():
    def inner():
        raise KeyError("private value 123")

    try:
        inner()
    except KeyError as error:
        summary = safe_summary(error)
    assert summary.startswith("KeyError at ")
    assert "private value" not in summary
