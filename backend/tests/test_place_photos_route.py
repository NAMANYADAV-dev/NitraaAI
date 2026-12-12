"""
Tests for POST /api/place-photos (app/api/routes/place_photos.py).

The search itself is tested in test_place_photos.py; here: the body checks,
the per-visitor limit, "disabled" without a contact, and that the route
passes ONLY the guess on to the search. No internet (conftest.py).
"""

import httpx
import pytest

from app.api.routes import place_photos as route
from app.core.config import Settings
from app.services.location import place_photos

from tests.test_place_photos import CONTACT, FakeWikimedia, answer, page


def switch_on(monkeypatch, fake: FakeWikimedia | None = None, **change):
    settings = Settings(_env_file=None, **{"place_photos_enabled": True, "wikimedia_contact": CONTACT, **change})
    monkeypatch.setattr(place_photos, "get_settings", lambda: settings)
    monkeypatch.setattr(place_photos, "MIN_GAP_S", 0.0)
    if fake is not None:
        monkeypatch.setattr(place_photos, "_transport", httpx.MockTransport(fake.handle))


def test_photos_come_back(client, monkeypatch):
    fake = FakeWikimedia(named=answer(page("File:Golden Temple at night.jpg", index=1)))
    switch_on(monkeypatch, fake)
    response = client.post("/api/place-photos", json={"place_name": "Golden Temple", "city": "Amritsar"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "found" and body["photos"][0]["author"] == "Jane & Co"
    assert body["photos"][0]["thumb_url"].startswith("https://upload.wikimedia.org/")


def test_only_the_guess_is_sent(client, monkeypatch):
    fake = FakeWikimedia(near=answer(page("File:Temple.jpg", index=1)))
    switch_on(monkeypatch, fake)
    client.post("/api/place-photos", json={"place_name": "Golden Temple", "city": "Amritsar",
                                           "latitude": 31.620012, "longitude": 74.876512})
    sent = fake.requests[0]
    assert sent.url.host == "commons.wikimedia.org"
    assert sent.url.params["ggscoord"] == "31.620|74.877"           # rounded to about 100 m
    assert CONTACT in sent.headers["user-agent"]
    assert "cookie" not in sent.headers


def test_disabled_without_a_contact(client, monkeypatch):
    switch_on(monkeypatch, wikimedia_contact="")
    response = client.post("/api/place-photos", json={"place_name": "Golden Temple"})
    assert response.status_code == 200 and response.json()["status"] == "disabled"


def test_nothing_to_search_is_skipped(client, monkeypatch):
    switch_on(monkeypatch)
    assert client.post("/api/place-photos", json={}).json()["status"] == "skipped"


@pytest.mark.parametrize("body", [
    {"place_name": "x" * 201},
    {"city": "y" * 201},
    {"latitude": 91, "longitude": 0},
    {"latitude": 0, "longitude": -181},
    {"latitude": "north"},
])
def test_bad_bodies_are_refused(client, monkeypatch, body):
    switch_on(monkeypatch)
    assert client.post("/api/place-photos", json=body).status_code == 422


def test_per_visitor_limit(client, monkeypatch):
    switch_on(monkeypatch, FakeWikimedia())
    monkeypatch.setattr(route, "visitor_limiter", route.RateLimiter("2/minute", route.client_key))
    codes = [client.post("/api/place-photos", json={"place_name": f"Place {n}"}).status_code for n in range(3)]
    assert codes == [200, 200, 429]
