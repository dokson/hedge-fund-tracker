"""
Whether a price lookup heard back from every provider it asked.

A lookup that comes back empty means "no price" only when every provider
answered. If one was blocked, timed out or rate-limited, the price may well
exist: callers that remember misses (``app.backtest.price_cache``) must not
record that one. Providers report such failures with ``note_provider_failure``;
a caller wraps the lookup in ``tracking`` and reads ``failed`` afterwards. The
state is context-local, so concurrent lookups never see each other's failures.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from app.utils.metrics import PRICE_LOOKUP_FAILURES, PRICE_RATE_LIMITED

__all__ = ["LookupStatus", "failed_response", "note_provider_failure", "tracking"]


@dataclass
class LookupStatus:
    """
    The outcome of one tracked lookup: ``failed`` once any provider could not answer.
    """

    failed: bool = False


_current: ContextVar[LookupStatus | None] = ContextVar("price_lookup_status", default=None)


def note_provider_failure(provider: str | None = None, *, rate_limited: bool = False) -> None:
    """
    Mark a lookup incomplete. Only count a new failure, not a skipped or partial lookup.
    """
    status = _current.get()
    if status is not None:
        status.failed = True
    if provider is not None:
        PRICE_LOOKUP_FAILURES.labels(provider=provider).inc()
        if rate_limited:
            PRICE_RATE_LIMITED.labels(provider=provider).inc()


def failed_response(provider: str, status: int | None) -> bool:
    """
    Record HTTP or API failures, not ordinary unknown-symbol replies (400/404).
    """
    if not isinstance(status, int) or (status < 500 and status not in (401, 403, 408, 429)):
        return False
    note_provider_failure(provider, rate_limited=status == 429)
    return True


@contextmanager
def tracking() -> Iterator[LookupStatus]:
    """
    Track the provider failures of the lookups run inside the block.
    """
    status = LookupStatus()
    token = _current.set(status)
    try:
        yield status
    finally:
        _current.reset(token)
