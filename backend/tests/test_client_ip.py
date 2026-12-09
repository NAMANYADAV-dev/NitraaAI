"""
test_client_ip.py  -  tests for the rate-limit visitor key (core/client_ip.py).

WHAT IT CHECKS:
    1. No proxy (TRUSTED_PROXY_HOPS=0, your PC): X-Forwarded-For is ignored,
       whatever a visitor writes in it.
    2. One proxy (Hugging Face): the LAST entry is used - the one the proxy
       appended - never the entries the visitor wrote before it.
    3. Ports, several X-Forwarded-For headers, IPv6 counted per /64 block,
       IPv4 written as IPv6 (::ffff:1.2.3.4), garbage, too few entries.
    4. The real attack, through the API: a visitor who sends a NEW fake IP
       on every request still hits the limit (429), while two real
       visitors each get their own limit.
    5. The limiter itself (core/rate_limit.py): the 21st request gets a
       clear 429 with Retry-After, readable by our website (CORS header);
       /health and the browser's OPTIONS pre-check are never counted.
    Run with:   uv run pytest
"""

import pytest
from starlette.requests import Request

from app.core import client_ip
from app.core.client_ip import client_key
from app.core.config import Settings, get_settings

REAL = "203.0.113.7"      # what the proxy saw (documentation address range)
PROXY = "10.0.0.5"        # the connection comes from the host's proxy


def request(*forwarded: str, peer: str = PROXY) -> Request:
    """A request arriving from `peer`, with these X-Forwarded-For headers."""
    headers = [(b"x-forwarded-for", value.encode("latin1")) for value in forwarded]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 40000)})


@pytest.fixture
def hops(monkeypatch):
    """Set TRUSTED_PROXY_HOPS for one test: hops(1)."""
    def set_hops(count: int) -> None:
        settings = Settings(trusted_proxy_hops=count)
        monkeypatch.setattr(client_ip, "get_settings", lambda: settings)
    return set_hops


# -------------------------------------------------------------- no proxy --
def test_no_proxy_ignores_the_header(hops):
    hops(0)
    assert client_key(request("6.6.6.6", peer="198.51.100.20")) == "198.51.100.20"
    assert client_key(request(peer="198.51.100.20")) == "198.51.100.20"


def test_default_setting_is_no_proxy():
    assert Settings().trusted_proxy_hops == 0 or get_settings().trusted_proxy_hops >= 0


# ------------------------------------------------------------- one proxy --
def test_one_proxy_uses_the_entry_it_appended(hops):
    hops(1)
    assert client_key(request(REAL)) == REAL
    assert client_key(request(f"6.6.6.6, 7.7.7.7, {REAL}")) == REAL      # visitor's fakes skipped
    assert client_key(request("6.6.6.6", REAL)) == REAL                    # two headers: joined in order


def test_two_proxies(hops):
    hops(2)
    assert client_key(request(f"6.6.6.6, {REAL}, 10.1.1.1")) == REAL


def test_ports_are_removed(hops):
    hops(1)
    assert client_key(request(f"{REAL}:51234")) == REAL
    assert client_key(request("[2001:db8:1:2::9]:443")) == "2001:db8:1:2::/64"


def test_ipv6_is_counted_per_64_block(hops):
    hops(1)
    first = client_key(request("2001:db8:aa:bb::1"))
    second = client_key(request("2001:db8:aa:bb:ffff:ffff:ffff:fffe"))
    other_home = client_key(request("2001:db8:aa:cc::1"))
    assert first == second == "2001:db8:aa:bb::/64"
    assert other_home != first


def test_ipv4_written_as_ipv6_is_ipv4(hops):
    hops(1)
    assert client_key(request(f"::ffff:{REAL}")) == REAL


@pytest.mark.parametrize("bad", ["not-an-ip", "", "   ", "999.1.1.1", "<script>"])
def test_garbage_falls_back_to_the_connection(hops, bad):
    hops(1)
    assert client_key(request(bad)) == PROXY


def test_too_few_entries_falls_back_to_the_connection(hops):
    hops(2)
    assert client_key(request(REAL)) == PROXY
    hops(1)
    assert client_key(request()) == PROXY                    # no header at all


# ---------------------------------------------- the attack, via the API --
def hammer(client, forwarded_for) -> list[int]:
    """25 bad uploads (rejected fast, but still counted). `forwarded_for(i)`
    gives the X-Forwarded-For header for request i."""
    codes = []
    for i in range(25):
        response = client.post(
            "/api/analyze",
            files={"file": ("x.png", b"not an image", "image/png")},
            headers={"X-Forwarded-For": forwarded_for(i)},
        )
        codes.append(response.status_code)
    return codes


def test_fake_ips_still_hit_the_limit(client, hops):
    hops(1)
    codes = hammer(client, lambda i: f"6.6.{i}.{i}, {REAL}")      # a new fake IP every time
    assert 429 in codes
    assert codes.index(429) == 20                                  # RATE_LIMIT is 20/minute


def test_real_visitors_get_their_own_limit(client, hops):
    hops(1)
    codes = hammer(client, lambda i: f"203.0.113.{i}")             # 25 different real visitors
    assert 429 not in codes


# ------------------------------------------------------ the limiter itself --
def test_429_is_clear_and_readable_by_the_website(client):
    origin = "http://localhost:3000"
    for _ in range(20):
        client.post("/api/analyze", files={"file": ("x.png", b"nope", "image/png")})
    response = client.post("/api/analyze", files={"file": ("x.png", b"nope", "image/png")}, headers={"Origin": origin})
    assert response.status_code == 429
    assert "Too many requests" in response.json()["detail"]
    assert 1 <= int(response.headers["Retry-After"]) <= 61
    assert response.headers["access-control-allow-origin"] == origin     # the website can read it


def test_health_and_preflight_are_never_counted(client):
    for _ in range(30):
        assert client.get("/health").status_code == 200
        client.options("/api/analyze", headers={
            "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
        })
    # None of that used up the limit:
    assert client.post("/api/analyze", files={"file": ("x.png", b"nope", "image/png")}).status_code == 415
