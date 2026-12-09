"""
test_nominatim.py  -  tests for the address lookup (location/nominatim.py).

NO INTERNET: every test talks to a FAKE Nominatim (httpx.MockTransport),
which records each request and answers what the test wants. So the tests
are fast, always give the same result, and never send anything to
OpenStreetMap.

WHAT IT CHECKS:
    1. A normal answer becomes a clean address (place, road, city, state,
       postcode, country, code, full line, OpenStreetMap link, attribution).
    2. The request follows Nominatim's rules and our privacy promise:
       our server address from settings, /reverse, the app's User-Agent,
       and the position rounded to 3 decimals (about 100 m) - never more.
    3. No address there (open sea) -> not_found, and it is kept.
    4. Down (500), too many requests (429), slow (over the time limit),
       no network, not JSON -> unavailable, never an error, and NOT kept,
       so the next upload tries again.
    5. Untrusted answers: long or multi-line names are cut and cleaned, a
       bad country code or OpenStreetMap id is dropped, a non-object answer
       is unavailable, an empty one is not_found.
    6. The cache: nearby positions that round the same are asked once,
       callers get copies, and only the newest 1,000 (here 3) are kept.
    7. Requests are spaced out (here 0.2 s; 1.1 s on the real server),
       even when several uploads ask at the same moment.
    8. Switched off by the site owner -> disabled, nothing is sent.
       Impossible positions -> not_found, nothing is sent.

    The tests make the waits short (MIN_GAP_S, TIMEOUT_S) so they run fast.
    Run with:   uv run pytest
"""

import asyncio
import time

import httpx
import pytest

from app.core.config import Settings
from app.services.location import nominatim
from app.services.location.nominatim import lookup_address

SERVER = "https://nominatim.test"
GOLDEN_TEMPLE = (31.620167, 74.875)

# What Nominatim answers for the Golden Temple (trimmed real answer).
FOUND = {
    "osm_type": "node",
    "osm_id": 11807309058,
    "name": "Harmandir Sahib",
    "display_name": "Harmandir Sahib, Golden Temple Road, Hussainpura, Amritsar, Punjab, 143001, India",
    "address": {
        "amenity": "Harmandir Sahib",
        "road": "Golden Temple Road",
        "suburb": "Hussainpura",
        "city": "Amritsar",
        "state": "Punjab",
        "postcode": "143001",
        "country": "India",
        "country_code": "in",
    },
}
OCEAN = {"error": "Unable to geocode"}


# ------------------------------------------------------------------ helpers --
class FakeNominatim:
    """A pretend Nominatim. `answer` is a dict (sent as JSON), an int (an
    error status), an httpx.Response, an exception to raise, or a function
    of the request returning one of those. `delay` makes it slow."""

    def __init__(self, answer=FOUND, delay: float = 0.0):
        self.answer = answer
        self.delay = delay
        self.requests: list[httpx.Request] = []
        self.times: list[float] = []

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.times.append(time.monotonic())
        if self.delay:
            await asyncio.sleep(self.delay)
        answer = self.answer(request) if callable(self.answer) else self.answer
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        if isinstance(answer, int):
            return httpx.Response(answer, text="error")
        return httpx.Response(200, json=answer)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


def run(fake: FakeNominatim, *positions: tuple[float, float]):
    """Look up positions one after another; a list of results."""
    async def go():
        async with fake.client() as client:
            return [await lookup_address(lat, lon, client=client) for lat, lon in positions]
    return asyncio.run(go())


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Every test: empty cache, short waits, lookup switched on, fake server."""
    nominatim.clear_cache()
    monkeypatch.setattr(nominatim, "MIN_GAP_S", 0.0)
    monkeypatch.setattr(nominatim, "TIMEOUT_S", 0.5)
    settings = Settings(address_lookup_enabled=True, nominatim_url=SERVER + "/", nominatim_user_agent="NetraAI-test/1.0")
    monkeypatch.setattr(nominatim, "get_settings", lambda: settings)
    yield
    nominatim.clear_cache()


# ------------------------------------------------------- a normal answer --
def test_found_address_is_read():
    [result] = run(FakeNominatim(), GOLDEN_TEMPLE)
    assert result.status == "found"
    assert result.place_name == "Harmandir Sahib"
    assert result.road == "Golden Temple Road" and result.suburb == "Hussainpura"
    assert (result.city, result.state, result.postcode) == ("Amritsar", "Punjab", "143001")
    assert (result.country, result.country_code) == ("India", "IN")
    assert result.display_name.startswith("Harmandir Sahib, Golden Temple Road")
    assert result.osm_url == "https://www.openstreetmap.org/node/11807309058"
    assert result.attribution == "© OpenStreetMap contributors"
    assert result.license_url == "https://www.openstreetmap.org/copyright"


def test_place_name_falls_back_to_what_is_there():
    unnamed = {**FOUND, "name": ""}
    assert run(FakeNominatim(unnamed), GOLDEN_TEMPLE)[0].place_name == "Harmandir Sahib"    # the amenity
    nominatim.clear_cache()
    road_only = {**FOUND, "name": None, "address": {"road": "Mall Road", "city": "Amritsar", "country": "India"}}
    assert run(FakeNominatim(road_only), GOLDEN_TEMPLE)[0].place_name == "Mall Road"


# ---------------------------------------------- rules and privacy --
def test_request_follows_the_rules_and_sends_only_rounded_position():
    fake = FakeNominatim()
    [result] = run(fake, GOLDEN_TEMPLE)
    [request] = fake.requests
    assert str(request.url).startswith(SERVER + "/reverse?")          # no "//reverse"
    assert request.headers["User-Agent"] == "NetraAI-test/1.0"
    params = dict(request.url.params)
    assert params["lat"] == "31.620" and params["lon"] == "74.875"     # 3 decimals, not 31.620167
    assert params["format"] == "jsonv2" and params["zoom"] == "18" and params["addressdetails"] == "1"
    assert (result.sent_latitude, result.sent_longitude) == (31.62, 74.875)


def test_never_more_than_three_decimals_leave_the_server():
    fake = FakeNominatim()
    run(fake, (-33.856784123, 151.215297456), (51.50072919, -0.12462051))
    for request in fake.requests:
        for name in ("lat", "lon"):
            assert len(request.url.params[name].split(".")[1]) == 3


# ---------------------------------------------------- no address --
def test_open_sea_is_not_found_and_kept():
    fake = FakeNominatim(OCEAN)
    first, second = run(fake, (0.5, -30.0), (0.5, -30.0))
    assert first.status == second.status == "not_found"
    assert len(fake.requests) == 1                    # the answer was kept


# ----------------------------------------------------- failures --
@pytest.mark.parametrize(
    "answer",
    [500, 429, 403, httpx.ConnectError("no network"), httpx.Response(200, text="<html>not json</html>")],
    ids=["down", "too-many", "blocked", "no-network", "not-json"],
)
def test_failures_are_unavailable_and_not_kept(answer):
    fake = FakeNominatim(answer)
    first, second = run(fake, GOLDEN_TEMPLE, GOLDEN_TEMPLE)
    assert first.status == second.status == "unavailable"
    assert (first.sent_latitude, first.sent_longitude) == (31.62, 74.875)
    assert len(fake.requests) == 2                    # not kept: asked again


def test_slow_server_gives_up_in_time():
    fake = FakeNominatim(delay=2.0)
    start = time.monotonic()
    [result] = run(fake, GOLDEN_TEMPLE)
    assert result.status == "unavailable"
    assert time.monotonic() - start < 1.5             # TIMEOUT_S is 0.5 here


def test_failure_then_success():
    replies = iter([503, FOUND])
    fake = FakeNominatim(lambda _request: next(replies))
    first, second = run(fake, GOLDEN_TEMPLE, GOLDEN_TEMPLE)
    assert (first.status, second.status) == ("unavailable", "found")


# ------------------------------------------------ untrusted answers --
def test_hostile_answer_is_cleaned():
    hostile = {
        "osm_type": "javascript:alert(1)//",
        "osm_id": 5,
        "name": "Temple\n\n   of   " + "x" * 10_000,
        "display_name": "y" * 5_000,
        "address": {"city": ["not", "text"], "town": "Amritsar", "country": "India", "country_code": "<s>"},
    }
    [result] = run(FakeNominatim(hostile), GOLDEN_TEMPLE)
    assert result.status == "found"
    assert result.place_name.startswith("Temple of xxx") and len(result.place_name) == 200
    assert "\n" not in result.place_name
    assert len(result.display_name) == 400
    assert result.city == "Amritsar"                  # the list was skipped, "town" used
    assert result.country_code is None                # "<s>" is not a 2-letter code
    assert result.osm_url is None                     # unknown osm_type


def test_bad_osm_id_gives_no_link():
    for osm_id in ("123", -4, 0, None):
        nominatim.clear_cache()
        [result] = run(FakeNominatim({**FOUND, "osm_id": osm_id}), GOLDEN_TEMPLE)
        assert result.status == "found" and result.osm_url is None


@pytest.mark.parametrize(("answer", "status"), [([1, 2, 3], "unavailable"), ("text", "unavailable"), ({}, "not_found")])
def test_odd_answers(answer, status):
    assert run(FakeNominatim(answer), GOLDEN_TEMPLE)[0].status == status


# ------------------------------------------------------------- cache --
def test_nearby_positions_are_asked_once():
    fake = FakeNominatim()
    results = run(fake, GOLDEN_TEMPLE, (31.62021, 74.87502), (31.6198, 74.8751))   # all round to 31.62, 74.875
    assert len(fake.requests) == 1
    assert all(r.city == "Amritsar" for r in results)


def test_callers_get_copies():
    fake = FakeNominatim()
    first, _ = run(fake, GOLDEN_TEMPLE, GOLDEN_TEMPLE)
    first.city = "Changed"
    [again] = run(fake, GOLDEN_TEMPLE)
    assert again.city == "Amritsar"


def test_only_the_newest_answers_are_kept(monkeypatch):
    monkeypatch.setattr(nominatim, "CACHE_SIZE", 3)
    fake = FakeNominatim()
    places = [(10.0, 10.0), (20.0, 20.0), (30.0, 30.0), (40.0, 40.0)]
    run(fake, *places)                                # the 4th pushes out the 1st
    run(fake, places[3], places[1])                   # still kept: no new request
    assert len(fake.requests) == 4
    run(fake, places[0])                              # was dropped: asked again
    assert len(fake.requests) == 5


def test_kept_answers_are_forgotten_after_an_hour(monkeypatch):
    """Privacy promise: a kept address is dropped after CACHE_TTL_S."""
    clock = [1000.0]
    monkeypatch.setattr(nominatim.time, "monotonic", lambda: clock[0])
    fake = FakeNominatim()
    run(fake, GOLDEN_TEMPLE)
    clock[0] += nominatim.CACHE_TTL_S - 1
    run(fake, GOLDEN_TEMPLE)                          # 59:59 later: still kept
    assert len(fake.requests) == 1
    clock[0] += 2
    run(fake, (10.0, 10.0))                           # any lookup clears the old ones
    assert len(nominatim._cache) == 1                 # only the new place is kept
    run(fake, GOLDEN_TEMPLE)                          # forgotten: asked again
    assert len(fake.requests) == 3


def test_only_the_rounded_position_and_address_are_kept():
    run(FakeNominatim(), GOLDEN_TEMPLE)
    [(key, (_, result))] = nominatim._cache.items()
    assert key == (31.62, 74.875)                     # rounded, not the photo's exact position
    assert result.sent_latitude == 31.62


# ----------------------------------------------------------- spacing --
def test_requests_are_spaced_out_even_when_asked_together(monkeypatch):
    monkeypatch.setattr(nominatim, "MIN_GAP_S", 0.2)
    monkeypatch.setattr(nominatim, "TIMEOUT_S", 5.0)
    fake = FakeNominatim()

    async def together():
        async with fake.client() as client:
            return await asyncio.gather(*(lookup_address(lat, 0.0, client=client) for lat in (1.0, 2.0, 3.0)))

    results = asyncio.run(together())
    assert [r.status for r in results] == ["found"] * 3
    gaps = [b - a for a, b in zip(fake.times, fake.times[1:])]
    assert len(gaps) == 2 and all(gap >= 0.19 for gap in gaps)


# ------------------------------------------------ nothing is sent --
def test_switched_off_sends_nothing(monkeypatch):
    off = Settings(address_lookup_enabled=False, nominatim_url=SERVER)
    monkeypatch.setattr(nominatim, "get_settings", lambda: off)
    fake = FakeNominatim()
    [result] = run(fake, GOLDEN_TEMPLE)
    assert result.status == "disabled" and result.sent_latitude is None
    assert fake.requests == []


def test_impossible_position_sends_nothing():
    fake = FakeNominatim()
    results = run(fake, (91.0, 10.0), (10.0, -181.0))
    assert [r.status for r in results] == ["not_found", "not_found"]
    assert fake.requests == []
