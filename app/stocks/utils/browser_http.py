from curl_cffi import requests
from curl_cffi.requests import Response


def browser_get(url: str, *, timeout: float = 10, **kwargs) -> Response:
    """
    GET for public endpoints that refuse clients not looking like a browser.

    A browser User-Agent alone is not enough: these sites also check the TLS and
    HTTP/2 fingerprint, so the whole handshake impersonates Chrome. Never pass a
    User-Agent of your own, it would contradict the fingerprint.
    """
    return requests.get(url, impersonate="chrome", timeout=timeout, **kwargs)
