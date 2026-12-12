"""
Tests for the Wikipedia summary of the AI-guessed place
(services/location/wikipedia.py and POST /api/place-summary).

NO INTERNET: a fake Wikipedia (httpx.MockTransport) records every request.

WHAT IT CHECKS:
    1. A normal answer: title, first sentences, link, Wikipedia's position,
       and the distance from the AI's guess (far away = flagged).
    2. PRIVACY: only "name city" is sent, never the position; our
       User-Agent with the contact.
    3. Skipped: disambiguation pages, other namespaces, odd links, empty or
       tiny texts. Pronunciation brackets removed, long texts cut.
    4. Kept answers: asked once; the distance still follows each guess.
    5. Wikipedia says no / slow / not JSON / wrong shape -> unavailable.
    6. Off / no contact -> disabled; nothing to search -> skipped.
    7. The route: body checks, per-visitor limit.
"""

import asyncio

import httpx
import pytest

from app.api.routes import place_summary as route
from app.core.config import Settings
from app.services.location import wikipedia
from app.services.location.wikipedia import FAR_KM, MAX_SUMMARY, distance_km, find_place_summary

CONTACT = "https://example.invalid/netraai-test"
GOLDEN_TEXT = ("The Golden Temple is a gurdwara located in Amritsar, Punjab, India. "
               "It is the pre-eminent spiritual site of Sikhism.")


def article(title="Golden Temple", extract=GOLDEN_TEXT, *, index=1, lat=31.62, lon=74.8765,
            url=None, disambiguation=False, ns=0) -> dict:
    page = {"ns": ns, "title": title, "index": index, "extract": extract,
            "fullurl": url or f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"}
    if lat is not None:
        page["coordinates"] = [{"lat": lat, "lon": lon, "primary": True, "globe": "earth"}]
    if disambiguation:
        page["pageprops"] = {"disambiguation": ""}
    return page


def answer(*pages):
    return {"batchcomplete": True, "query": {"pages": list(pages)}}


class FakeWikipedia:
    def __init__(self, reply=None, delay=0.0):
        self.reply = answer(article()) if reply is None else reply
        self.delay = delay
        self.requests: list[httpx.Request] = []

    async def handle(self, request):
        self.requests.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.reply, Exception):
            raise self.reply
        if isinstance(self.reply, httpx.Response):
            return self.reply
        if isinstance(self.reply, int):
            return httpx.Response(self.reply)
        return httpx.Response(200, json=self.reply)


def switch_on(monkeypatch, fake=None, **change):
    settings = Settings(_env_file=None, **{"wikipedia_enabled": True, "wikimedia_contact": CONTACT, **change})
    monkeypatch.setattr(wikipedia, "get_settings", lambda: settings)
    monkeypatch.setattr(wikipedia, "MIN_GAP_S", 0.0)
    monkeypatch.setattr(wikipedia, "TIMEOUT_S", 1.0)
    if fake is not None:
        monkeypatch.setattr(wikipedia, "_transport", httpx.MockTransport(fake.handle))


def find(**search):
    return asyncio.run(find_place_summary(**{"place_name": None, **search}))


GOLDEN = {"place_name": "Golden Temple", "city": "Amritsar", "latitude": 31.62, "longitude": 74.87}


# ------------------------------------------------------------- 1. found --
def test_summary_is_found(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia())
    result = find(**GOLDEN)
    assert result.status == "found" and result.title == "Golden Temple"
    assert result.summary == GOLDEN_TEXT
    assert result.page_url == "https://en.wikipedia.org/wiki/Golden_Temple"
    assert (result.latitude, result.longitude) == (31.62, 74.8765)
    assert result.distance_km is not None and result.distance_km < 1 and not result.far_from_guess


def test_far_article_is_flagged(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia())
    result = find(place_name="Golden Temple", latitude=48.86, longitude=2.29)   # guess in Paris
    assert result.distance_km > FAR_KM and result.far_from_guess


def test_no_position_no_distance(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia(answer(article(lat=None))))
    result = find(**GOLDEN)
    assert result.status == "found" and result.latitude is None and result.distance_km is None


def test_distance_formula():
    assert distance_km(28.6129, 77.2295, 19.0760, 72.8777) == pytest.approx(1150, abs=15)   # Delhi-Mumbai
    assert distance_km(10, 10, 10, 10) == 0


# ----------------------------------------------------------- 2. privacy --
def test_only_name_and_city_are_sent(monkeypatch):
    fake = FakeWikipedia()
    switch_on(monkeypatch, fake)
    find(**GOLDEN)
    assert len(fake.requests) == 1
    sent = fake.requests[0]
    assert sent.url.host == "en.wikipedia.org"
    assert sent.url.params["gsrsearch"] == "Golden Temple Amritsar"
    assert "31.62" not in str(sent.url) and "74.87" not in str(sent.url)
    assert CONTACT in sent.headers["user-agent"] and "cookie" not in sent.headers


def test_search_syntax_is_removed(monkeypatch):
    fake = FakeWikipedia()
    switch_on(monkeypatch, fake)
    find(place_name='insource:"evil" -x', city="Amritsar")
    assert fake.requests[0].url.params["gsrsearch"] == "insource evil x Amritsar"


# ---------------------------------------------------------- 3. skipping --
def test_disambiguation_is_skipped(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia(answer(
        article("Golden Temple (disambiguation)", "Golden Temple may refer to many places in Asia.", index=1, disambiguation=True),
        article(index=2))))
    assert find(**GOLDEN).title == "Golden Temple"


def test_ranking_follows_index(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia(answer(
        article("Amritsar", "Amritsar is a city in the north-western Indian state of Punjab.", index=2),
        article(index=1))))
    assert find(**GOLDEN).title == "Golden Temple"


@pytest.mark.parametrize("page", [
    article(url="http://en.wikipedia.org/wiki/X"),
    article(url="https://en.wikipedia.org.evil.example/wiki/X"),
    article(url="https://evil.example/wiki/X"),
    article(url="javascript:alert(1)"),
    article(extract=""),
    article(extract="Too short."),
    article(ns=2),
])
def test_unusable_articles_give_none(monkeypatch, page):
    switch_on(monkeypatch, FakeWikipedia(answer(page)))
    assert find(**GOLDEN).status == "none"


@pytest.mark.parametrize(("lat", "lon"), [(91, 0), (0, 181), ("31.6", 0), (True, 0)])
def test_odd_positions_are_dropped(monkeypatch, lat, lon):
    switch_on(monkeypatch, FakeWikipedia(answer(article(lat=lat, lon=lon))))
    result = find(**GOLDEN)
    assert result.status == "found" and result.latitude is None


def test_pronunciation_is_removed(monkeypatch):
    text = "The Eiffel Tower ( EYE-fəl; French: Tour Eiffel [tuʁ ɛfɛl] ) is a lattice tower in Paris, France."
    switch_on(monkeypatch, FakeWikipedia(answer(article("Eiffel Tower", text))))
    assert find(place_name="Eiffel Tower").summary == "The Eiffel Tower is a lattice tower in Paris, France."


def test_control_characters_and_long_text(monkeypatch):
    text = "Line\x00one.‮ " + "A long sentence about the place. " * 60
    switch_on(monkeypatch, FakeWikipedia(answer(article(extract=text))))
    summary = find(**GOLDEN).summary
    assert len(summary) <= MAX_SUMMARY and "\x00" not in summary and "‮" not in summary
    assert summary.endswith(".")


# ------------------------------------------------------------ 4. cache --
def test_asked_once_but_distance_follows_each_guess(monkeypatch):
    fake = FakeWikipedia()
    switch_on(monkeypatch, fake)
    near = find(**GOLDEN)
    far = find(place_name="golden temple", city="AMRITSAR", latitude=48.86, longitude=2.29)
    assert len(fake.requests) == 1
    assert not near.far_from_guess and far.far_from_guess


def test_failures_are_not_kept(monkeypatch):
    fake = FakeWikipedia(503)
    switch_on(monkeypatch, fake)
    assert find(**GOLDEN).status == "unavailable"
    fake.reply = answer(article())
    assert find(**GOLDEN).status == "found"


# ------------------------------------------------------ 5. unavailable --
@pytest.mark.parametrize("reply", [
    403, 429, 500,
    httpx.ConnectError("no network"),
    httpx.Response(200, text="<html>not json</html>"),
    {"error": {"code": "cirrussearch-too-busy-error"}},
    {"query": {"pages": "nope"}},
    ["a", "list"],
])
def test_wikipedia_problems_are_unavailable(monkeypatch, reply):
    switch_on(monkeypatch, FakeWikipedia(reply))
    assert find(**GOLDEN).status == "unavailable"


def test_slow_wikipedia_is_unavailable(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia(delay=3))
    monkeypatch.setattr(wikipedia, "TIMEOUT_S", 0.1)
    assert find(**GOLDEN).status == "unavailable"


def test_nothing_found_is_none(monkeypatch):
    switch_on(monkeypatch, FakeWikipedia({"batchcomplete": True}))
    assert find(**GOLDEN).status == "none"


# --------------------------------------------------- 6. off / skipped --
@pytest.mark.parametrize("change", [
    {"wikipedia_enabled": False}, {"wikimedia_contact": ""}, {"wikimedia_contact": "bad\ncontact"},
])
def test_disabled_sends_nothing(monkeypatch, change):
    fake = FakeWikipedia()
    switch_on(monkeypatch, fake, **change)
    assert find(**GOLDEN).status == "disabled" and fake.requests == []


def test_nothing_to_search_is_skipped(monkeypatch):
    fake = FakeWikipedia()
    switch_on(monkeypatch, fake)
    assert find(place_name="  ", latitude=31.6, longitude=74.8).status == "skipped" and fake.requests == []


# ------------------------------------------------------------ 7. route --
def test_route_returns_the_summary(client, monkeypatch):
    switch_on(monkeypatch, FakeWikipedia())
    body = client.post("/api/place-summary", json=GOLDEN).json()
    assert body["status"] == "found" and body["title"] == "Golden Temple" and body["license"] == "CC BY-SA 4.0"


@pytest.mark.parametrize("body", [
    {"place_name": "x" * 201}, {"city": "y" * 201}, {"latitude": 91}, {"longitude": -181}, {"latitude": "north"},
])
def test_route_refuses_bad_bodies(client, monkeypatch, body):
    switch_on(monkeypatch)
    assert client.post("/api/place-summary", json=body).status_code == 422


def test_route_per_visitor_limit(client, monkeypatch):
    switch_on(monkeypatch, FakeWikipedia())
    monkeypatch.setattr(route, "visitor_limiter", route.RateLimiter("2/minute", route.client_key))
    codes = [client.post("/api/place-summary", json={"place_name": f"Place {n}"}).status_code for n in range(3)]
    assert codes == [200, 200, 429]
