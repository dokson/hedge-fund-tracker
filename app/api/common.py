"""
Shared API infrastructure: the rate limiter, request validation, and JSON-safe
serialization.

Lives in its own module so routers (``app/api/*``) can import these without an
import cycle back to ``app.server`` (which includes those routers).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException, Request
from limits import RateLimitItem, parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter

from app.patterns import CUSIP_RE, QUARTER_RE, TICKER_RE

if TYPE_CHECKING:
    import pandas as pd

# Counters live in the worker's memory, so each worker enforces its own budget.
# Keyed by client IP for now (pre-auth); once accounts are the norm, key by user id.
_storage = MemoryStorage()
_rate_limiter = FixedWindowRateLimiter(_storage)

# Every /api route. Static files (/database/*, the SPA and its assets) are not
# counted: one page view fans out to many of them.
API_RATE_LIMIT = parse("120/minute")
# The AI endpoints share one bucket: each call costs a provider request.
AI_RATE_LIMIT = parse("10/minute")
# Credential endpoints get their own, much tighter bucket: at the API-wide
# limit a single client could try 120 passwords — or trigger 120 password
# reset emails to a third party — every minute.
AUTH_RATE_LIMIT = parse("10/minute")

_API_BUCKET = "api"
_AI_BUCKET = "ai"
_AUTH_BUCKET = "auth"


def client_ip(request: Request) -> str:
    """
    The caller's address, the key every rate-limit bucket is counted under.
    """
    return request.client.host if request.client else "127.0.0.1"


def _enforce(limit: RateLimitItem, bucket: str, request: Request, detail: str) -> None:
    """
    Count one request against the caller's bucket; answer 429 once it is spent.
    """
    if not _rate_limiter.hit(limit, bucket, client_ip(request)):
        raise HTTPException(
            status_code=429, detail=detail, headers={"Retry-After": str(limit.get_expiry())}
        )


async def enforce_api_rate_limit(request: Request) -> None:
    """
    Dependency for every /api route.
    """
    _enforce(API_RATE_LIMIT, _API_BUCKET, request, "Too many requests. Try again in a minute.")


async def enforce_ai_rate_limit(request: Request) -> None:
    """
    Dependency for the AI endpoints, on top of the API-wide limit.
    """
    _enforce(AI_RATE_LIMIT, _AI_BUCKET, request, "Too many AI requests. Try again in a minute.")


async def enforce_auth_rate_limit(request: Request) -> None:
    """
    Dependency for the fastapi-users credential routers, shared across them so
    rotating between login and forgot-password doesn't multiply the allowance.
    """
    _enforce(
        AUTH_RATE_LIMIT,
        _AUTH_BUCKET,
        request,
        "Too many authentication attempts. Try again in a minute.",
    )


def reset_auth_rate_limit(ip: str) -> None:
    """
    Clear one client's credential bucket.
    """
    _rate_limiter.clear(AUTH_RATE_LIMIT, _AUTH_BUCKET, ip)


def reset_rate_limits() -> None:
    """
    Empty every bucket of every client.
    """
    _storage.reset()


async def _json_object(request: Request) -> dict[str, object]:
    """
    Parse the request body as a JSON object, rejecting anything else with 422.
    """
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="Request body must be valid JSON") from None
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Request body must be a JSON object")
    return body


def _require_quarter(quarter: str | None) -> str:
    """
    Validate a quarter string is YYYYQ[1-4]; raise 422 otherwise.
    """
    if not quarter or not QUARTER_RE.match(quarter):
        raise HTTPException(status_code=422, detail="quarter must be in YYYYQ[1-4] format")
    return quarter


def _require_ticker(ticker: str | None) -> str:
    """
    Validate and normalise a ticker to upper-case; raise 422 otherwise.
    """
    if not ticker or not TICKER_RE.match(ticker.upper()):
        raise HTTPException(status_code=422, detail="Invalid ticker format")
    return ticker.upper()


def _require_cusip(cusip: str | None) -> str:
    """
    Validate and normalise a 9-char CUSIP to upper-case; raise 422 otherwise.
    """
    if not cusip or not CUSIP_RE.match(cusip.upper()):
        raise HTTPException(status_code=422, detail="CUSIP must be 9 alphanumeric characters")
    return cusip.upper()


def _df_to_json_safe_records(df: pd.DataFrame) -> list[dict[str, object]]:
    """
    Convert a pandas DataFrame to a list of records, replacing values that are not
    valid in standard JSON (±Infinity, NaN) with None so the browser's JSON.parse accepts them.

    Args:
        df: Input DataFrame; arbitrary dtypes are supported (numeric, object, datetime).

    Returns:
        Records ready for JSON serialization, with ±Infinity and NaN replaced by None.
    """
    import numpy as np

    cleaned = df.replace([np.inf, -np.inf], np.nan).astype(object)
    return cleaned.where(cleaned.notna(), None).to_dict(orient="records")  # type: ignore[return-value]
