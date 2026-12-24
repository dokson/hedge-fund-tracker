from collections.abc import Iterator
from contextlib import contextmanager

from curl_cffi import requests
from curl_cffi.requests import Response, WebSocket

_BROWSER = "chrome"


def browser_get(url: str, *, timeout: float = 10, **kwargs) -> Response:
    """
    GET for public endpoints that refuse clients not looking like a browser.

    A browser User-Agent alone is not enough: these sites also check the TLS and
    HTTP/2 fingerprint, so the whole handshake impersonates Chrome. Never pass a
    User-Agent of your own, it would contradict the fingerprint.
    """
    return requests.get(url, impersonate=_BROWSER, timeout=timeout, **kwargs)


def browser_post(url: str, *, timeout: float = 10, **kwargs) -> Response:
    """
    POST with the same impersonation as ``browser_get``.
    """
    return requests.post(url, impersonate=_BROWSER, timeout=timeout, **kwargs)


@contextmanager
def browser_websocket(url: str, *, timeout: float = 10, **kwargs) -> Iterator[WebSocket]:
    """
    A WebSocket opened with the same impersonation as ``browser_get``, closed on exit.
    """
    with requests.Session(impersonate=_BROWSER) as session:
        ws = session.ws_connect(url, timeout=timeout, **kwargs)
        try:
            yield ws
        finally:
            ws.close()
