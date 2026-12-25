"""
Read/browse endpoints the frontend uses to fetch CSV-backed data: raw database
file serving, quarter discovery, the per-quarter aggregated analysis, and stock
price history.

Named `data` (not `database`) to avoid confusion with the `app.database`
data-access package this router reads through.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.common import (
    _df_to_json_safe_records,
    _require_quarter,
    _require_ticker,
    enforce_api_rate_limit,
)
from app.api.paths import DATABASE_DIR, _safe_db_path
from app.auth.dependencies import require_local_or_superuser
from app.database import STOCKS_FILE
from app.database.locks import file_lock
from app.database.quarters import last_usable_quarter
from app.database.stocks import stocks_lock
from app.patterns import QUARTER_RE
from app.stocks.libraries.assetfeed import AssetFeed, AssetFeedError
from app.utils.pd import atomic_write_text

router = APIRouter(tags=["data"])

# Applied per route: the raw file reads below feed the frontend's per-fund CSV
# fan-out (hundreds of files per view), so only they stay outside the API limit.
_api_rate_limited = [Depends(enforce_api_rate_limit)]

# Upper bound for a single database-file upload (the largest CSVs are well under this).
_MAX_UPLOAD_BYTES = 50 * 1024 * 1024


@router.get("/database/{filepath:path}")
def get_database_file(filepath: str) -> Response:
    """
    Serve a raw CSV/JSON file from the database directory.

    Args:
        filepath: Path relative to the database root.

    Returns:
        The file contents with a CSV or JSON media type.

    Raises:
        HTTPException: 400 on unsafe path, 404 if the file is missing.
    """
    file_path = _safe_db_path(filepath)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {filepath}")
    content = file_path.read_text(encoding="utf-8")
    media_type = "text/csv" if filepath.endswith(".csv") else "application/json"
    return Response(content=content, media_type=media_type)


@router.put(
    "/database/{filepath:path}",
    dependencies=[Depends(require_local_or_superuser), *_api_rate_limited],
)
async def put_database_file(filepath: str, request: Request) -> dict[str, bool]:
    """
    Overwrite a database file with the raw request body.

    Args:
        filepath: Path relative to the database root.
        request: The incoming request whose body is written verbatim.

    Returns:
        ``{"ok": True}`` on success.

    Raises:
        HTTPException: 400 on unsafe path, directory target, or non-UTF-8 content;
            413 on oversized body.
    """
    file_path = _safe_db_path(filepath)
    if file_path.is_dir():
        raise HTTPException(status_code=400, detail="Path is a directory")

    # Reject oversized uploads via Content-Length *before* buffering the body into
    # memory; the post-read check is the fallback for missing/chunked length headers.
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large")

    body = await request.body()
    if len(body) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Body must be valid UTF-8") from exc

    def _write() -> None:
        """
        Write the body atomically under the file's lock (the stocks lock for stocks.csv).
        """
        file_path.parent.mkdir(parents=True, exist_ok=True)
        if file_path == DATABASE_DIR.resolve() / STOCKS_FILE:
            with stocks_lock():
                atomic_write_text(file_path, text)
        else:
            with file_lock(file_path):
                atomic_write_text(file_path, text)

    await run_in_threadpool(_write)
    return {"ok": True}


@router.get("/api/database/quarters", dependencies=_api_rate_limited)
def list_quarters() -> list[str]:
    """
    List all available quarter folders (YYYYQ[1-4]), sorted chronologically.
    """
    if not DATABASE_DIR.exists():
        return []
    return sorted(d.name for d in DATABASE_DIR.iterdir() if d.is_dir() and QUARTER_RE.match(d.name))


@router.get("/api/database/quarters/latest", dependencies=_api_rate_limited)
def latest_quarter() -> dict[str, str | None]:
    """
    Return the newest quarter with enough filings to be analysed, or ``{"quarter": None}`` if
    empty.

    Centralizes "latest quarter" resolution on the backend so the frontend
    doesn't have to sort the list itself or judge whether a quarter is complete.
    """
    if not DATABASE_DIR.exists():
        return {"quarter": None}
    filings = {
        d.name: sum(1 for _ in d.glob("*.csv"))
        for d in DATABASE_DIR.iterdir()
        if d.is_dir() and QUARTER_RE.match(d.name)
    }
    return {"quarter": last_usable_quarter(filings)}


@router.get("/api/database/quarters/{quarter}", dependencies=_api_rate_limited)
def list_quarter_funds(quarter: str) -> list[str]:
    """
    List the fund file stems present in a given quarter.

    Args:
        quarter: Quarter string in YYYYQ[1-4] format.

    Returns:
        Sorted fund-file stems (filenames without the .csv suffix).

    Raises:
        HTTPException: 422 on invalid quarter, 404 if the quarter is missing.
    """
    sanitized_quarter = _require_quarter(quarter)
    quarter_dir = _safe_db_path(sanitized_quarter)
    if not quarter_dir.exists() or not quarter_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Quarter not found: {sanitized_quarter}")
    return [f.stem for f in sorted(quarter_dir.glob("*.csv"))]


@router.get("/api/database/quarters/{quarter}/analysis", dependencies=_api_rate_limited)
def quarter_analysis_endpoint(quarter: str) -> list[dict[str, object]]:
    """
    Return the per-ticker aggregated quarter analysis.

    Replaces the per-fund CSV fan-out previously done client-side: the frontend
    gets a pre-aggregated leaderboard in a single request instead of fetching
    every fund's CSV.

    Args:
        quarter: Quarter string in YYYYQ[1-4] format.

    Returns:
        JSON-safe per-ticker analysis records (empty list if no data).

    Raises:
        HTTPException: 422 on invalid quarter, 404 if the quarter is missing.
    """
    from app.analysis.stocks import quarter_analysis

    sanitized_quarter = _require_quarter(quarter)
    quarter_dir = _safe_db_path(sanitized_quarter)
    if not quarter_dir.exists() or not quarter_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Quarter not found: {sanitized_quarter}")
    df = quarter_analysis(sanitized_quarter)
    if df is None or df.empty:
        return []
    return _df_to_json_safe_records(df)


@router.get("/api/stocks/{ticker}/history", dependencies=_api_rate_limited)
def stock_price_history(ticker: str, range: str = "5y") -> dict[str, object]:
    """
    Return monthly close prices for a ticker over the requested range.

    Args:
        ticker: Stock ticker (validated/normalised to alphanumeric + ``.-``).
        range: yfinance period string (e.g. "1y", "3y", "5y", "10y", "max").

    Returns:
        ``{"ticker", "range", "points": [{"date", "close"}, ...]}``.

    Raises:
        HTTPException: 400 on invalid ticker or unsupported range.
    """
    sanitized = ticker.strip().upper()
    if not sanitized or len(sanitized) > 16 or not all(c.isalnum() or c in ".-" for c in sanitized):
        raise HTTPException(status_code=400, detail="Invalid ticker")

    allowed_ranges = {"ytd", "1y", "2y", "3y", "5y", "10y", "max"}
    if range not in allowed_ranges:
        raise HTTPException(
            status_code=400, detail=f"Invalid range; allowed: {sorted(allowed_ranges)}"
        )

    from app.stocks.price_fetcher import PriceFetcher

    points = PriceFetcher.get_history(sanitized, range)
    return {"ticker": sanitized, "range": range, "points": points}


@router.get("/api/stocks/{ticker}/attention", dependencies=_api_rate_limited)
def stock_attention(ticker: str) -> dict[str, object]:
    """
    Return the last days of AssetFeed mentions and sentiment for a ticker.

    Args:
        ticker: Stock ticker (validated and upper-cased).

    Returns:
        ``{"ticker", "configured", "days": [{"date", "mentions", "sentiment"?}, ...]}``.
        ``configured`` is false, and nothing is fetched, without ASSETFEED_API_KEY.
        A null value is unknown, not zero; "sentiment" is absent when there is no value.

    Raises:
        HTTPException: 422 on invalid ticker, 502 if AssetFeed cannot answer.
    """
    sanitized = _require_ticker(ticker)
    if not AssetFeed.is_configured():
        return {"ticker": sanitized, "configured": False, "days": []}
    try:
        days = AssetFeed.get_daily_attention(sanitized)
    except AssetFeedError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"ticker": sanitized, "configured": True, "days": days}
