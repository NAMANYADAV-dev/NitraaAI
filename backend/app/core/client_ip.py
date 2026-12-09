"""
client_ip.py  -  who is this visitor? (for the rate limit)

WHAT IT DOES:
    `client_key(request)` returns the address the rate limit counts
    requests under: the visitor's real IP, even behind a host's proxy,
    in a way the visitor cannot fake.

WHY IT IS NEEDED:
    On Hugging Face Spaces (and most hosts) every request reaches us
    through the host's proxy, so the connection's own address is the
    PROXY's. Counting that would put ALL visitors under one shared limit.

    The proxy writes the address it saw into the X-Forwarded-For header.
    But a visitor can send that header too, with anything in it:

        X-Forwarded-For: 6.6.6.6, 203.0.113.7
                         ^^^^^^^  ^^^^^^^^^^^
                         written  appended by the host's proxy:
                         by the   the address it really saw
                         visitor

    Each proxy APPENDS, so only entries counted FROM THE RIGHT can be
    trusted, one per proxy of our own. TRUSTED_PROXY_HOPS says how many:
        0  no proxy (your PC): use the connection's own address and IGNORE
           the header completely
        1  one proxy (Hugging Face Spaces): the last entry
    (uvicorn's own --forwarded-allow-ips='*' takes the FIRST entry - the
    one the visitor wrote - so it is not used.)

IPv6:
    One home or phone usually gets a whole IPv6 /64 block (billions of
    addresses), so an attacker could use a new address per request. IPv6
    is therefore counted per /64 block; IPv4 per address.

CHECK AFTER DEPLOYING (see the deploy notes): send requests with a fake
X-Forwarded-For; they must still hit the limit.
"""

import ipaddress

from fastapi import Request

from app.core.config import get_settings


def _address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """An IP from "1.2.3.4", "1.2.3.4:5678", "2001:db8::1" or "[2001:db8::1]:443"."""
    text = text.strip()
    if text.startswith("["):                       # [IPv6]:port
        text = text[1 : text.find("]")] if "]" in text else ""
    elif text.count(":") == 1:                     # IPv4:port
        text = text.split(":", 1)[0]
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def _key(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    """IPv4 as is; IPv6 as its /64 block (one home or phone)."""
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:                    # ::ffff:1.2.3.4 is really IPv4
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network(f"{address}/64", strict=False))
    return str(address)


def client_key(request: Request) -> str:
    """The rate-limit key for this request (see the top of this file)."""
    direct = request.client.host if request.client else ""
    direct_address = _address(direct)
    fallback = _key(direct_address) if direct_address else (direct or "unknown")

    hops = get_settings().trusted_proxy_hops
    if hops <= 0:
        return fallback                            # no proxy of ours: the header is not trusted

    entries = [
        entry.strip()
        for header in request.headers.getlist("x-forwarded-for")
        for entry in header.split(",")
        if entry.strip()
    ]
    if len(entries) < hops:
        return fallback                            # did not come through our proxy as expected
    address = _address(entries[-hops])
    return _key(address) if address else fallback
