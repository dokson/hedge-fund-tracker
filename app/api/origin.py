"""
Refuses requests that a web page of another site makes the visitor's browser send.

Local mode has no login, so any page open in the operator's browser could otherwise drive the
tool: a cross-site POST needs no CORS preflight, and a DNS name re-pointed at 127.0.0.1 is
same-origin with the API, which makes the provider keys readable.
"""

from __future__ import annotations

import os
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from app.auth import backend

# Read from env var (comma-separated). Defaults to localhost dev origins so a
# fresh checkout works without configuration. In production, set ALLOWED_ORIGINS
# explicitly to your domain(s); never leave wildcards in a public deployment.
_default_origins = "http://localhost:5173,http://localhost:8000,http://127.0.0.1:8000"
ALLOWED_ORIGINS = [
    o.strip() for o in os.environ.get("ALLOWED_ORIGINS", _default_origins).split(",") if o.strip()
]

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _hostname(url: str) -> str | None:
    """
    The lower-case host of a URL, or None when it has none or is malformed.
    """
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _is_private_name(host: str) -> bool:
    """
    True for a host no public DNS record can claim: an IP, a bare name, *.localhost, *.local.
    """
    if "." not in host or host.endswith((".localhost", ".local")):
        return True
    try:
        ip_address(host)
    except ValueError:
        return False
    return True


async def refuse_foreign_pages(request: Request) -> None:
    """
    Dependency for every route: 403 for a DNS-rebound host in local mode, and for a write sent
    by another site's page. Clients that are not browsers send no Origin and pass.
    """
    host = _hostname(f"//{request.headers.get('host', '')}")
    if not backend.COOKIE_SECURE and not (
        host and (_is_private_name(host) or host in map(_hostname, ALLOWED_ORIGINS))
    ):
        raise HTTPException(status_code=403, detail="Host not allowed")

    origin = request.headers.get("origin")
    if request.method in _SAFE_METHODS or not origin or origin in ALLOWED_ORIGINS:
        return
    # The Vite proxy rewrites Host but forwards Sec-Fetch-Site, so the browser's verdict wins.
    site = request.headers.get("sec-fetch-site")
    if site == "same-origin" or (site is None and _hostname(origin) == host):
        return
    raise HTTPException(status_code=403, detail="Cross-site request refused")
