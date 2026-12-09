"""
test_analysis_gate.py  -  tests for "a few analyses at once, none forever"
(core/analysis_gate.py and its use in api/routes/analyze.py).

WHAT IT CHECKS:
    1. Slots: with 2 slots a 3rd analysis waits; it gets the slot when one
       frees up, or "503 busy" (with Retry-After) when none does in time.
    2. A slot is always given back - after success, after an error, after
       the time limit.
    3. Bad files are turned away BEFORE taking a slot.
    4. The time limit: a slow tool stops the analysis with "503 took too
       long", and the tools after it never start.
    Run with:   uv run pytest
"""

import asyncio
import time

import pytest
from fastapi import HTTPException

from app.api.routes import analyze as analyze_route
from app.core import analysis_gate
from app.core.analysis_gate import BUSY_MESSAGE, SLOW_MESSAGE, AnalysisGate, Deadline
from app.core.config import Settings


@pytest.fixture
def settings(monkeypatch):
    """Use these gate settings for one test: settings(slots=1, wait=0.1)."""
    def use(slots: int = 2, wait: float = 20.0, limit: float = 90.0) -> None:
        chosen = Settings(max_concurrent_analyses=slots, analysis_queue_wait_s=wait, analysis_time_limit_s=limit)
        monkeypatch.setattr(analysis_gate, "get_settings", lambda: chosen)
    return use


# ------------------------------------------------------------------ slots --
def test_third_analysis_waits_then_gets_a_freed_slot(settings):
    settings(slots=2, wait=2.0)
    gate = AnalysisGate()
    order: list[str] = []

    async def job(name: str, hold_s: float) -> None:
        async with gate.slot():
            order.append(f"{name} start")
            await asyncio.sleep(hold_s)
            order.append(f"{name} end")

    async def main() -> None:
        await asyncio.gather(job("a", 0.2), job("b", 0.3), job("c", 0.0))

    asyncio.run(main())
    assert order.index("c start") > order.index("a end")       # c waited for a slot
    assert gate.free_slots == 2                                 # all given back


def test_busy_when_no_slot_frees_up_in_time(settings):
    settings(slots=1, wait=0.1)
    gate = AnalysisGate()

    async def main() -> HTTPException:
        async def hold() -> None:
            async with gate.slot():
                await asyncio.sleep(0.5)

        holder = asyncio.create_task(hold())
        await asyncio.sleep(0.01)
        with pytest.raises(HTTPException) as error:
            async with gate.slot():
                pass
        await holder
        return error.value

    error = asyncio.run(main())
    assert error.status_code == 503
    assert error.detail == BUSY_MESSAGE
    assert error.headers == {"Retry-After": "10"}
    assert gate.free_slots == 1


def test_slot_given_back_after_an_error(settings):
    settings(slots=1, wait=0.1)
    gate = AnalysisGate()

    async def main() -> None:
        with pytest.raises(ValueError):
            async with gate.slot():
                raise ValueError("a tool crashed")
        async with gate.slot():                                 # still usable
            pass

    asyncio.run(main())
    assert gate.free_slots == 1


# ------------------------------------------------------------- time limit --
def test_deadline():
    Deadline(limit_s=10).check()                                # fresh: fine
    late = Deadline(limit_s=0.01)
    time.sleep(0.03)
    with pytest.raises(HTTPException) as error:
        late.check()
    assert error.value.status_code == 503
    assert error.value.detail == SLOW_MESSAGE


# -------------------------------------------------------- through the API --
def test_api_busy(client, png_bytes, settings):
    settings(slots=0, wait=0.05)                                # never a free slot
    response = client.post("/api/analyze", files={"file": ("a.png", png_bytes, "image/png")})
    assert response.status_code == 503
    assert response.json()["detail"] == BUSY_MESSAGE
    assert response.headers["Retry-After"] == "10"


def test_api_bad_file_never_takes_a_slot(client, settings):
    settings(slots=0, wait=0.05)
    response = client.post("/api/analyze", files={"file": ("a.png", b"not an image", "image/png")})
    assert response.status_code == 415                          # rejected, not "busy"


def test_api_too_slow_stops_before_the_next_tool(client, png_bytes, settings, monkeypatch):
    settings(slots=1, limit=0.2)
    started: list[str] = []
    real_metadata = analyze_route.analyze_metadata

    def slow_metadata(data):
        started.append("metadata")
        time.sleep(0.4)
        return real_metadata(data)

    def watched_noise(data):
        started.append("noise")
        raise AssertionError("must not run after the time limit")

    monkeypatch.setattr(analyze_route, "analyze_metadata", slow_metadata)
    monkeypatch.setattr(analyze_route, "analyze_noise", watched_noise)

    response = client.post("/api/analyze", files={"file": ("a.png", png_bytes, "image/png")})
    assert response.status_code == 503
    assert response.json()["detail"] == SLOW_MESSAGE
    assert started == ["metadata"]                              # the slow tool finished; nothing after it
    assert analysis_gate.gate.free_slots == 1                   # slot given back


def test_api_normal_analysis_still_works(client, png_bytes, settings):
    settings(slots=1)
    response = client.post("/api/analyze", files={"file": ("a.png", png_bytes, "image/png")})
    assert response.status_code == 200
    assert analysis_gate.gate.free_slots == 1
