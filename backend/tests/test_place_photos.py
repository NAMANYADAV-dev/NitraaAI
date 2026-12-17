"""
test_place_photos.py  -  tests for the photos of the AI-guessed place
(services/location/place_photos.py).

NO INTERNET: every test talks to a FAKE Wikimedia Commons (httpx.MockTransport)
that records each request. conftest.py also points the default transport at
a fake, so nothing can reach Wikimedia.

WHAT IT CHECKS:
    1. A normal answer gives up to 3 photos with author, licence and page,
       best match first.
    2. PRIVACY / what is sent: only the guessed name + city, or the
       position rounded to about 100 m; our User-Agent with the contact.
    3. Position first, the name search only when the position finds nothing.
    4. Only real photos: no maps/logos/flags, no SVG/PDF/TIFF, no tiny
       icons, no links off Wikimedia's hosts, no duplicates.
    5. Untrusted text: HTML and control characters removed, texts cut,
       search syntax removed from the query.
    6. Kept answers: same search asked once (any capitals), copies handed
       out, expiry after a day, size limit, failures not kept.
    7. Wikimedia says no (403/429/500, slow, no network, not JSON, wrong
       shape) -> unavailable. Never raises.
    8. Off: switched off, no contact, or a bad contact -> disabled, nothing
       sent. Nothing to search with -> skipped.
    Run with:   uv run pytest
"""

import asyncio

import httpx
import pytest

from app.core.config import Settings
from app.services.location import place_photos
from app.services.location.place_photos import MAX_PHOTOS, find_place_photos, is_available

CONTACT = "https://example.invalid/netraai-test"


# ------------------------------------------------------------------ helpers --
def page(title: str, *, mime: str = "image/jpeg", width: int = 2000, height: int = 1500,
         thumb: str | None = None, page_url: str | None = None, index: int | None = None,
         artist='<a href="//commons.wikimedia.org/wiki/User:Jane">Jane &amp; Co</a>',
         license_name="CC BY-SA 4.0", license_url="https://creativecommons.org/licenses/by-sa/4.0") -> dict:
    """One result page, shaped like Wikimedia's formatversion=2 answer."""
    slug = title.replace(" ", "_")
    result = {
        "ns": 6,
        "title": title,
        "imageinfo": [{
            "mime": mime,
            "width": width,
            "height": height,
            "thumburl": thumb or f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{slug}/500px-{slug}",
            "thumbwidth": 500,
            "thumbheight": 375,
            "descriptionurl": page_url or f"https://commons.wikimedia.org/wiki/{slug}",
            "extmetadata": {
                "Artist": {"value": artist},
                "LicenseShortName": {"value": license_name},
                "LicenseUrl": {"value": license_url},
            },
        }],
    }
    if index is not None:
        result["index"] = index
    return result


def answer(*pages: dict) -> dict:
    return {"batchcomplete": True, "query": {"pages": list(pages)}}


NOTHING = {"batchcomplete": True}          # what Wikimedia sends when it finds nothing


class FakeWikimedia:
    """A pretend Commons API. `near` answers position searches, `named`
    answers text searches: a dict (JSON), an int (error status), an
    httpx.Response or an exception."""

    def __init__(self, near=NOTHING, named=None, delay: float = 0.0):
        self.near = near
        self.named = answer(page("File:Golden Temple at night.jpg", index=1)) if named is None else named
        self.delay = delay
        self.requests: list[httpx.Request] = []

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        reply = self.near if request.url.params.get("generator") == "geosearch" else self.named
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        if isinstance(reply, int):
            return httpx.Response(reply, text="Please respect our robot policy")
        return httpx.Response(200, json=reply)

    def params(self, n: int = 0) -> dict:
        return dict(self.requests[n].url.params)

    def kinds(self) -> list[str | None]:
        return [r.url.params.get("generator") for r in self.requests]


def run(fake: FakeWikimedia, *searches: dict):
    """Run searches one after another; a list of results."""
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)) as client:
            return [await find_place_photos(client=client, **search) for search in searches]
    return asyncio.run(go())


def one(fake: FakeWikimedia, **search):
    return run(fake, search)[0]


GOLDEN = {"place_name": "Golden Temple", "city": "Amritsar", "latitude": 31.62001, "longitude": 74.87651}


def use_settings(monkeypatch, **change) -> Settings:
    settings = Settings(_env_file=None, **{"place_photos_enabled": True, "wikimedia_contact": CONTACT, **change})
    monkeypatch.setattr(place_photos, "get_settings", lambda: settings)
    return settings


@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    """Every test: a contact set, no spacing wait, a short time limit."""
    use_settings(monkeypatch)
    monkeypatch.setattr(place_photos, "MIN_GAP_S", 0.0)
    monkeypatch.setattr(place_photos, "TIMEOUT_S", 2.0)


# ------------------------------------------------------- 1. normal answers --
def test_photos_are_found_with_credit():
    fake = FakeWikimedia(near=answer(
        page("File:Golden_Temple_at_night.jpg"),
        page("File:Harmandir Sahib.jpg"),
    ))
    result = one(fake, **GOLDEN)
    assert result.status == "found"
    assert result.searched_by == "position"
    assert [p.title for p in result.photos] == ["Golden Temple at night", "Harmandir Sahib"]
    photo = result.photos[0]
    assert photo.thumb_url.startswith("https://upload.wikimedia.org/")

    assert photo.page_url.startswith("https://commons.wikimedia.org/wiki/")
    assert photo.author == "Jane & Co"
    assert photo.license == "CC BY-SA 4.0"
    assert photo.license_url == "https://creativecommons.org/licenses/by-sa/4.0"
    assert (photo.thumb_width, photo.thumb_height) == (500, 375)
    assert result.source == "Wikimedia Commons"
    assert "not where your photo was taken" in result.note


def test_at_most_three_photos():
    fake = FakeWikimedia(near=answer(*(page(f"File:Photo {n}.jpg") for n in range(8))))
    assert len(one(fake, **GOLDEN).photos) == MAX_PHOTOS == 3


def test_text_search_keeps_wikimedias_ranking():
    fake = FakeWikimedia(named=answer(
        page("File:Third.jpg", index=3),
        page("File:First.jpg", index=1),
        page("File:Second.jpg", index=2),
    ))
    result = one(fake, place_name="Golden Temple")
    assert [p.title for p in result.photos] == ["First", "Second", "Third"]


def test_nothing_found_is_none():
    fake = FakeWikimedia(near=NOTHING, named=NOTHING)
    result = one(fake, **GOLDEN)
    assert result.status == "none"
    assert result.photos == []


def test_only_unusable_files_is_none():
    fake = FakeWikimedia(near=NOTHING, named=answer(page("File:Amritsar locator map.png", mime="image/png")))
    assert one(fake, **GOLDEN).status == "none"


# ------------------------------------------------- 2. what is sent (privacy) --
def test_position_is_rounded_to_about_100_m():
    fake = FakeWikimedia(near=answer(page("File:A.jpg")))
    result = one(fake, **GOLDEN)
    assert fake.params()["ggscoord"] == "31.620|74.877"
    assert fake.params()["ggsradius"] == "1000"
    assert fake.params()["ggsnamespace"] == "6"            # files only
    assert result.query == "31.620,74.877"


def test_name_search_sends_only_place_and_city():
    fake = FakeWikimedia()
    one(fake, place_name="Golden Temple", city="Amritsar")
    params = fake.params()
    assert params["generator"] == "search"
    assert params["gsrsearch"] == "Golden Temple Amritsar"
    assert params["gsrnamespace"] == "6"
    # Nothing else about the photo or visitor is in the request.
    assert set(params) == {
        "action", "format", "formatversion", "prop", "iiprop", "iiurlwidth",
        "iiextmetadatafilter", "iiextmetadatalanguage", "generator", "gsrsearch", "gsrnamespace", "gsrlimit",
    }


def test_user_agent_names_the_app_and_contact():
    fake = FakeWikimedia()
    one(fake, place_name="Golden Temple")
    agent = fake.requests[0].headers["user-agent"]
    assert agent.startswith("NetraAI-PlacePhotos/0.1 (")
    assert CONTACT in agent
    assert "python-httpx" not in agent


def test_requests_go_only_to_the_configured_api(monkeypatch):
    use_settings(monkeypatch, wikimedia_api_url="https://commons.example.invalid/w/api.php")
    fake = FakeWikimedia()
    one(fake, place_name="Golden Temple")
    assert fake.requests[0].url.host == "commons.example.invalid"


def test_city_already_in_the_name_is_not_repeated():
    fake = FakeWikimedia()
    one(fake, place_name="Amritsar Railway Station", city="Amritsar")
    assert fake.params()["gsrsearch"] == "Amritsar Railway Station"


# ------------------------------------------------ 3. position, then the name --
def test_name_search_only_when_position_finds_nothing():
    fake = FakeWikimedia(near=answer(page("File:Near.jpg")))
    one(fake, **GOLDEN)
    assert fake.kinds() == ["geosearch"]

    place_photos.clear_cache()
    fake = FakeWikimedia(near=NOTHING)
    result = one(fake, **GOLDEN)
    assert fake.kinds() == ["geosearch", "search"]
    assert result.searched_by == "name"
    assert result.status == "found"


def test_position_failing_still_tries_the_name():
    fake = FakeWikimedia(near=503)
    result = one(fake, **GOLDEN)
    assert fake.kinds() == ["geosearch", "search"]
    assert result.status == "found"


def test_position_only():
    fake = FakeWikimedia(near=NOTHING)
    result = one(fake, place_name=None, latitude=31.62, longitude=74.876)
    assert fake.kinds() == ["geosearch"]
    assert result.status == "none"

    place_photos.clear_cache()
    fake = FakeWikimedia(near=500)
    assert one(fake, place_name=None, latitude=31.62, longitude=74.876).status == "unavailable"


@pytest.mark.parametrize("lat, lon", [(91, 0), (0, 181), (-90.5, 10), (float("nan"), 1), (None, 74.8), ("31", "74")])
def test_impossible_positions_are_not_sent(lat, lon):
    fake = FakeWikimedia()
    result = one(fake, place_name="Golden Temple", latitude=lat, longitude=lon)
    assert fake.kinds() == ["search"]
    assert result.searched_by == "name"


# ------------------------------------------------------ 4. only real photos --
@pytest.mark.parametrize("title", [
    "File:Amritsar location map.png",
    "File:Punjab map.jpg",
    "File:Golden Temple logo.png",
    "File:Flag of India.png",
    "File:Coat of arms of Punjab.png",
    "File:Temple floor plan.jpg",
    "File:Visitor chart.png",
])
def test_maps_logos_and_flags_are_skipped(title):
    fake = FakeWikimedia(near=answer(page(title), page("File:Real photo.jpg")))
    assert [p.title for p in one(fake, **GOLDEN).photos] == ["Real photo"]


@pytest.mark.parametrize("mime", ["image/svg+xml", "application/pdf", "image/tiff", "image/gif", "video/webm", None])
def test_only_jpeg_png_and_webp(mime):
    fake = FakeWikimedia(near=answer(page("File:Odd file.x", mime=mime)), named=NOTHING)
    assert one(fake, **GOLDEN).status == "none"


@pytest.mark.parametrize("mime", ["image/jpeg", "image/png", "image/webp"])
def test_photo_types_are_kept(mime):
    fake = FakeWikimedia(near=answer(page("File:Photo.x", mime=mime)))
    assert one(fake, **GOLDEN).status == "found"


@pytest.mark.parametrize("width, height", [(150, 1500), (1500, 199), (None, 1000), ("2000", "1500")])
def test_tiny_or_unknown_sizes_are_skipped(width, height):
    fake = FakeWikimedia(near=answer(page("File:Icon.jpg", width=width, height=height)), named=NOTHING)
    assert one(fake, **GOLDEN).status == "none"


@pytest.mark.parametrize("thumb", [
    "https://evil.example/x.jpg",
    "http://upload.wikimedia.org/x.jpg",                       # not https
    "https://upload.wikimedia.org.evil.example/x.jpg",
    "https://user@upload.wikimedia.org/x.jpg",
    "https://thumb.wikimedia.org.evil.example/x.jpg",
    "https://wikimedia.org/x.jpg",
    "https://upload.wikimedia.org:8443/x.jpg",
    "javascript:alert(1)",
    "//upload.wikimedia.org/x.jpg",
])
def test_thumbnails_must_be_https_on_wikimedia(thumb):
    fake = FakeWikimedia(near=answer(page("File:Photo.jpg", thumb=thumb)), named=NOTHING)
    assert one(fake, **GOLDEN).status == "none"


@pytest.mark.parametrize("page_url", ["https://evil.example/wiki/File:X.jpg", "http://commons.wikimedia.org/wiki/X", None])
def test_file_page_must_be_https_on_commons(page_url):
    item = page("File:Photo.jpg")
    item["imageinfo"][0]["descriptionurl"] = page_url
    fake = FakeWikimedia(near=answer(item), named=NOTHING)
    assert one(fake, **GOLDEN).status == "none"


def test_same_thumbnail_twice_is_shown_once():
    same = "https://upload.wikimedia.org/same.jpg"
    fake = FakeWikimedia(near=answer(page("File:A.jpg", thumb=same), page("File:B.jpg", thumb=same), page("File:C.jpg")))
    assert [p.title for p in one(fake, **GOLDEN).photos] == ["A", "C"]


# ------------------------------------------------------- 5. untrusted text --
def test_author_html_is_removed():
    fake = FakeWikimedia(near=answer(page(
        "File:A.jpg", artist='<span class="x"><a href="javascript:x">Ravi</a> &lt;script&gt;alert(1)&lt;/script&gt;</span>',
    )))
    author = one(fake, **GOLDEN).photos[0].author
    assert author == "Ravi <script>alert(1)</script>"          # shown as plain text by React
    assert "href" not in author and "span" not in author


def test_missing_credit_is_none_not_invented():
    item = page("File:A.jpg")
    item["imageinfo"][0]["extmetadata"] = {}
    fake = FakeWikimedia(near=answer(item))
    photo = one(fake, **GOLDEN).photos[0]
    assert (photo.author, photo.license, photo.license_url) == (None, None, None)


@pytest.mark.parametrize("bad", ["http://creativecommons.org/x", "javascript:alert(1)", 42, "https://user@cc.org/x"])
def test_licence_link_must_be_https(bad):
    fake = FakeWikimedia(near=answer(page("File:A.jpg", license_url=bad)))
    assert one(fake, **GOLDEN).photos[0].license_url is None


def test_long_and_odd_texts_are_cleaned_and_cut():
    fake = FakeWikimedia(near=answer(page(
        "File:" + "Long_name_" * 40 + ".jpg",
        artist="A\u0000B‮C\n\tD" + "x" * 500,
        license_name="CC BY-SA 4.0 " + "y" * 200,
    )))
    photo = one(fake, **GOLDEN).photos[0]
    assert len(photo.title) <= place_photos.MAX_TITLE
    assert photo.author.startswith("A B C D")
    assert len(photo.author) <= place_photos.MAX_AUTHOR
    assert len(photo.license) <= place_photos.MAX_LICENSE


def test_file_name_becomes_a_readable_title():
    fake = FakeWikimedia(near=answer(page("File:Golden_Temple_from_the_east.JPEG")))
    assert one(fake, **GOLDEN).photos[0].title == "Golden Temple from the east"


@pytest.mark.parametrize("name, sent", [
    ('Golden "Temple" -insource:x', "Golden Temple insource x"),
    ("Temple\u0000\nAmritsar", "Temple Amritsar"),
    ("हरमंदिर साहिब", "हरमंदिर साहिब"),
    ("ਸ੍ਰੀ ਹਰਿਮੰਦਰ ਸਾਹਿਬ", "ਸ੍ਰੀ ਹਰਿਮੰਦਰ ਸਾਹਿਬ"),
])
def test_query_has_no_search_syntax(name, sent):
    fake = FakeWikimedia()
    one(fake, place_name=name)
    query = fake.params()["gsrsearch"]
    assert '"' not in query and ":" not in query and "-" not in query
    assert query == sent


def test_query_is_cut():
    fake = FakeWikimedia()
    one(fake, place_name="Temple " * 50, city="Amritsar")
    assert len(fake.params()["gsrsearch"]) <= place_photos.MAX_QUERY


# --------------------------------------------------------- 6. kept answers --
def test_same_search_is_asked_once_whatever_the_capitals():
    fake = FakeWikimedia()
    first, second = run(fake, {"place_name": "Golden Temple", "city": "Amritsar"},
                              {"place_name": "GOLDEN temple", "city": "amritsar"})
    assert len(fake.requests) == 1
    assert first.photos == second.photos


def test_callers_get_copies():
    fake = FakeWikimedia()
    first = one(fake, place_name="Golden Temple")
    first.photos[0].title = "changed"
    first.photos.clear()
    second = one(fake, place_name="Golden Temple")
    assert second.photos[0].title == "Golden Temple at night"


def test_none_is_kept_but_failures_are_not():
    fake = FakeWikimedia(named=NOTHING)
    run(fake, {"place_name": "Nowhere"}, {"place_name": "Nowhere"})
    assert len(fake.requests) == 1

    fake = FakeWikimedia(named=500)
    run(fake, {"place_name": "Somewhere"}, {"place_name": "Somewhere"})
    assert len(fake.requests) == 2


def test_kept_answers_expire_after_a_day(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(place_photos.time, "monotonic", lambda: clock[0])
    fake = FakeWikimedia()
    one(fake, place_name="Golden Temple")
    clock[0] += place_photos.CACHE_TTL_S - 1
    one(fake, place_name="Golden Temple")
    assert len(fake.requests) == 1
    clock[0] += 2
    one(fake, place_name="Golden Temple")
    assert len(fake.requests) == 2


def test_only_the_newest_answers_are_kept(monkeypatch):
    monkeypatch.setattr(place_photos, "CACHE_SIZE", 2)
    fake = FakeWikimedia()
    run(fake, *({"place_name": name} for name in ("One", "Two", "Three", "One")))
    assert len(fake.requests) == 4                              # "One" was dropped


# ---------------------------------------------------------- 7. failures --
@pytest.mark.parametrize("reply", [
    403, 429, 500, 503,
    httpx.ConnectError("no network"),
    httpx.ReadTimeout("slow"),
    httpx.Response(200, text="<html>not json</html>"),
    {"error": {"code": "badvalue", "info": "Unrecognized value"}},
    {"query": {"pages": "not a list"}},
    {"query": "nonsense"},
    ["not", "a", "dict"],
])
def test_failures_are_unavailable_and_never_raise(reply):
    fake = FakeWikimedia(named=reply)
    result = one(fake, place_name="Golden Temple")
    assert result.status == "unavailable"
    assert result.photos == []


def test_odd_pages_are_skipped_not_fatal():
    fake = FakeWikimedia(near=answer(
        "not a page", {"title": "File:No info.jpg"}, {"title": "File:Empty.jpg", "imageinfo": []},
        {"title": 42, "imageinfo": [{}]}, page("File:Good.jpg"),
    ))
    assert [p.title for p in one(fake, **GOLDEN).photos] == ["Good"]


def test_too_slow_is_unavailable(monkeypatch):
    monkeypatch.setattr(place_photos, "TIMEOUT_S", 0.2)
    fake = FakeWikimedia(delay=1.0)
    assert one(fake, place_name="Golden Temple").status == "unavailable"


def test_requests_are_spaced_out(monkeypatch):
    monkeypatch.setattr(place_photos, "MIN_GAP_S", 0.15)
    times: list[float] = []
    fake = FakeWikimedia(near=NOTHING)
    original = fake.handle

    async def timed(request):
        times.append(asyncio.get_running_loop().time())
        return await original(request)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(timed)) as client:
            await find_place_photos(client=client, **GOLDEN)

    asyncio.run(go())
    assert len(times) == 2
    assert times[1] - times[0] >= 0.14


def test_without_a_client_the_test_fake_is_used_never_wikimedia():
    # conftest.py points place_photos._transport at a fake that answers 503.
    result = asyncio.run(find_place_photos("Golden Temple", "Amritsar"))
    assert result.status == "unavailable"


# ------------------------------------------------- 8. switched off / nothing --
@pytest.mark.parametrize("change", [
    {"place_photos_enabled": False},
    {"wikimedia_contact": ""},
    {"wikimedia_contact": "   "},
    {"wikimedia_contact": "https://x.example\r\nX-Evil: 1"},
    {"wikimedia_contact": "x" * 201},
])
def test_switched_off_or_no_contact_sends_nothing(monkeypatch, change):
    use_settings(monkeypatch, **change)
    fake = FakeWikimedia()
    result = one(fake, **GOLDEN)
    assert result.status == "disabled"
    assert fake.requests == []
    assert is_available() is False


def test_available_with_a_contact():
    assert is_available() is True


@pytest.mark.parametrize("search", [
    {"place_name": None},
    {"place_name": "", "city": "  "},
    {"place_name": '"-:"'},
    {"place_name": None, "latitude": 200, "longitude": 5},
])
def test_nothing_to_search_with_is_skipped(search):
    fake = FakeWikimedia()
    assert one(fake, **search).status == "skipped"
    assert fake.requests == []


def test_thumbnails_from_the_thumb_host_are_moved_to_the_upload_host():
    # The API hands out thumb.wikimedia.org links, which answer browsers with
    # 429 Too Many Requests; the same path on upload.wikimedia.org loads.
    thumb = ("https://thumb.wikimedia.org/wikipedia/commons/thumb/d/d7/Golden.jpg/500px-Golden.jpg"
             "?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=thumbnail")
    result = one(FakeWikimedia(named=answer(page("File:Golden Temple.jpg", thumb=thumb, index=1))), place_name="Golden Temple")
    assert result.status == "found"
    assert result.photos[0].thumb_url == "https://upload.wikimedia.org/wikipedia/commons/thumb/d/d7/Golden.jpg/500px-Golden.jpg"


def test_upload_host_links_lose_only_the_tracking_query():
    thumb = "https://upload.wikimedia.org/wikipedia/commons/thumb/9/98/A%2C_B.jpg/500px-A%2C_B.jpg?utm_source=x"
    result = one(FakeWikimedia(named=answer(page("File:Golden Temple.jpg", thumb=thumb, index=1))), place_name="Golden Temple")
    assert result.photos[0].thumb_url == "https://upload.wikimedia.org/wikipedia/commons/thumb/9/98/A%2C_B.jpg/500px-A%2C_B.jpg"


@pytest.mark.parametrize(("artist", "expected"), [
    ('<span lang="en">Unknown author</span> <span>Unknown author</span>', "Unknown author"),
    ("Jane Jane", "Jane"),
    ("Jane Doe", "Jane Doe"),
    ("Anna Anna Anna", "Anna Anna Anna"),
])
def test_author_said_twice_is_said_once(artist, expected):
    fake = FakeWikimedia(named=answer(page("File:Golden Temple.jpg", artist=artist, index=1)))
    assert one(fake, place_name="Golden Temple").photos[0].author == expected
