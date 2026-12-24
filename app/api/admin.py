"""
Database maintenance endpoints: filing fetches (blocking + SSE-streamed),
ticker/CUSIP corrections, NASDAQ ticker-change detection/application, and
quarter-coverage gap reporting.

Business logic lives in service modules (``database.updater``,
``app.database``, ``app.stocks.ticker_changes``); these handlers only
parse/validate input and delegate, lazy-importing heavy deps per the project's
handler convention.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.common import _json_object, _require_cusip, _require_ticker
from app.api.sse import _make_sse_stream
from app.auth.dependencies import require_local_or_superuser

if TYPE_CHECKING:
    from app.stocks.ticker_changes import ApplyReport, TickerChangeReport

# Fetch jobs and database corrections are operator-only in a production posture.
router = APIRouter(tags=["admin"], dependencies=[Depends(require_local_or_superuser)])


def _optional_str(body: dict[str, object], key: str) -> str | None:
    """
    Read an optional string field, stripped; null/absent/blank map to None, other types to 422.
    """
    value = body.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise HTTPException(status_code=422, detail=f"{key} must be a string")
    return value.strip() or None


def _update_all() -> str:
    """
    Report actual writes; an up-to-date database may need none.
    """
    from database.updater import run_all_funds_report

    return f"Saved {run_all_funds_report()} new 13F report(s)."


@router.post("/api/update-all")
def update_all() -> dict[str, str]:
    """
    Regenerate all 13F reports (blocking; runs in a threadpool worker).
    """
    return {"message": _update_all()}


@router.post("/api/update-all/stream")
async def update_all_stream() -> StreamingResponse:
    """
    Regenerate all 13F reports, streaming progress over SSE.
    """
    return _make_sse_stream(_update_all)


def _fetch_nq() -> str:
    """
    Distinguish a failed save from a saved file with stale funds.
    """
    from database.updater import run_fetch_nq_filings

    outcome = run_fetch_nq_filings()
    if not outcome.saved:
        raise HTTPException(status_code=500, detail="Non-quarterly filings were not saved.")
    message = f"Saved {outcome.rows_saved} new non-quarterly filing row(s)."
    if outcome.failed_funds:
        message += f" Fetch failed; kept previous data for: {', '.join(outcome.failed_funds)}."
    return message


@router.post("/api/fetch-nq")
def fetch_nq() -> dict[str, str]:
    """
    Fetch the latest non-quarterly (13D/G, Form 4) filings (blocking; threadpool).
    """
    return {"message": _fetch_nq()}


@router.post("/api/fetch-nq/stream")
async def fetch_nq_stream() -> StreamingResponse:
    """
    Fetch the latest non-quarterly filings, streaming progress over SSE.
    """
    return _make_sse_stream(_fetch_nq)


@router.post("/api/update-ticker")
async def update_ticker_endpoint(request: Request) -> dict[str, str]:
    """
    Rename a ticker across stocks.csv and all filings.
    """
    from app.database import update_ticker

    body = await _json_object(request)
    old_ticker = _require_ticker(_optional_str(body, "old_ticker"))
    new_ticker = _require_ticker(_optional_str(body, "new_ticker"))
    new_company = _optional_str(body, "new_company")
    if not await run_in_threadpool(update_ticker, old_ticker, new_ticker, new_company=new_company):
        raise HTTPException(status_code=404, detail=f"Ticker {old_ticker} not found")
    return {"message": f"Ticker updated: {old_ticker} → {new_ticker}"}


@router.post("/api/update-cusip-ticker")
async def update_cusip_ticker_endpoint(request: Request) -> dict[str, str]:
    """
    Rename the ticker for a single CUSIP across the database.
    """
    from app.database import update_ticker_for_cusip

    body = await _json_object(request)
    cusip = _require_cusip(_optional_str(body, "cusip"))
    new_ticker = _require_ticker(_optional_str(body, "new_ticker"))
    new_company = _optional_str(body, "new_company")
    if not await run_in_threadpool(
        update_ticker_for_cusip, cusip, new_ticker, new_company=new_company
    ):
        raise HTTPException(status_code=404, detail=f"CUSIP {cusip} not found")
    return {"message": f"CUSIP {cusip} ticker updated to {new_ticker}"}


@router.get("/api/detect-ticker-changes", response_model=None)
def detect_ticker_changes_endpoint() -> TickerChangeReport:
    """
    Fetches recent symbol changes from NASDAQ and returns those applicable to stocks.csv.
    """
    from app.stocks.ticker_changes import detect_applicable_ticker_changes

    return detect_applicable_ticker_changes()


@router.post("/api/apply-ticker-changes", response_model=None)
def apply_ticker_changes_endpoint() -> ApplyReport:
    """
    Detects and applies all applicable ticker changes from NASDAQ across the entire database.
    """
    from app.stocks.ticker_changes import apply_ticker_changes

    return apply_ticker_changes()


@router.post("/api/funds-missing-quarters")
def funds_missing_quarters_endpoint() -> dict[str, object]:
    """
    Lists funds that are missing data for one or more available quarters.
    """
    from app.database import get_funds_missing_quarters

    missing = get_funds_missing_quarters()
    if not missing:
        message = "All tracked funds have complete quarter coverage."
    else:
        lines = [f"{fund}: missing {', '.join(quarters)}" for fund, quarters in missing.items()]
        message = f"{len(missing)} fund(s) with gaps:\n" + "\n".join(lines)
    return {"missing": missing, "message": message}
