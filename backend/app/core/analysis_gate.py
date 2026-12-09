"""
analysis_gate.py  -  "only a few analyses at once, and none forever".

WHAT IT DOES:
    1. SLOTS: at most MAX_CONCURRENT_ANALYSES images are analysed at the
       same time. A new upload waits up to ANALYSIS_QUEUE_WAIT_S for a free
       slot; if none frees up, it gets a polite "503 busy, try again" with
       Retry-After, instead of piling up.
    2. TIME LIMIT: one analysis may take at most ANALYSIS_TIME_LIMIT_S.
       The clock is checked before each tool starts; past the limit the
       analysis stops and answers "503 took too long".

WHY IT IS NEEDED:
    The free Hugging Face server has 2 CPUs and 16 GB memory. Each analysis
    keeps the image in memory several times over and keeps a CPU busy for
    a few seconds. Without a cap, 20 uploads at once (well inside the rate
    limit if they come from 20 visitors) would make everyone wait minutes,
    or run the server out of memory and crash it. With the cap, a few are
    served properly and the rest are told to retry.

WHY "BETWEEN TOOLS" AND NOT A HARD STOP:
    Python cannot safely kill a thread in the middle of its work. If we just
    stopped WAITING for it, the thread would keep using the CPU while its
    slot looked free - and the cap would be a lie. So a tool that has
    started is allowed to finish (each takes seconds at most), the slot is
    held until then, and no further tool starts.

NOTES:
    - Bad files are turned away BEFORE taking a slot (the security gate is
      cheap), so junk uploads cannot block real ones.
    - The rate limit (core/rate_limit.py) still counts per visitor; this is
      the cap for everyone together.
    - Counts are per server process, like the rate limit.
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException

from app.core.config import get_settings

BUSY_MESSAGE = "The server is busy with other images right now. Please try again in a few seconds."
SLOW_MESSAGE = "This image took too long to analyse, so the analysis was stopped. Please try a smaller image."


class AnalysisGate:
    """The shared slots. One object for the whole app (see `gate` below)."""

    def __init__(self) -> None:
        self._semaphore: asyncio.Semaphore | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._slots = 0

    def _get_semaphore(self) -> asyncio.Semaphore:
        # A semaphore belongs to one event loop. The server has one loop; tests
        # may start new ones, so make a fresh semaphore when the loop changes.
        loop = asyncio.get_running_loop()
        slots = get_settings().max_concurrent_analyses
        if self._semaphore is None or self._loop is not loop or self._slots != slots:
            self._semaphore = asyncio.Semaphore(max(0, slots))
            self._loop = loop
            self._slots = slots
        return self._semaphore

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        """`async with gate.slot():` - wait for a free slot, or 503 busy."""
        semaphore = self._get_semaphore()
        wait_s = get_settings().analysis_queue_wait_s
        try:
            await asyncio.wait_for(semaphore.acquire(), timeout=wait_s)
        except TimeoutError:
            raise HTTPException(
                status_code=503,
                detail=BUSY_MESSAGE,
                headers={"Retry-After": "10"},
            ) from None
        try:
            yield
        finally:
            semaphore.release()

    @property
    def free_slots(self) -> int:
        """Free slots right now (for tests and checks)."""
        semaphore = self._semaphore
        return semaphore._value if semaphore is not None else get_settings().max_concurrent_analyses


class Deadline:
    """The time limit of ONE analysis. Call `check()` before each tool."""

    def __init__(self, limit_s: float | None = None) -> None:
        self.limit_s = get_settings().analysis_time_limit_s if limit_s is None else limit_s
        self.started = time.monotonic()

    def check(self) -> None:
        if time.monotonic() - self.started > self.limit_s:
            raise HTTPException(status_code=503, detail=SLOW_MESSAGE)


gate = AnalysisGate()
