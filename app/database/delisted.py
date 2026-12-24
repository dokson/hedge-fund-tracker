"""
Persistence for the tracked stocks that no longer trade (``delisted_stocks.csv``),
with what the SEC Form 25 that removed each one says: ``Date`` is the day it was
filed, ``Filing`` its page on sec.gov.
"""

import csv

import app.database as _db
from app.database import DELISTED_STOCKS_FILE
from app.utils.pd import atomic_write_rows, escape_csv_text_rows

__all__ = ["load_delisted_stocks", "load_delisted_tickers", "save_delisted_stocks"]

_COLUMNS = [
    "Ticker",
    "Company",
    "Date",
    "Exchange",
    "Security",
    "Reason",
    "Effective",
    "Details",
    "Filing",
]


def load_delisted_stocks() -> dict[str, dict[str, str]]:
    """
    The registry rows by ticker, empty when it was never generated.
    """
    path = _db._safe_db_join(DELISTED_STOCKS_FILE)
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {row["Ticker"]: row for row in csv.DictReader(handle)}


def load_delisted_tickers() -> frozenset[str]:
    """
    The tickers of the delisted stocks.
    """
    return frozenset(load_delisted_stocks())


def save_delisted_stocks(rows: list[dict[str, str]]) -> None:
    """
    Writes the registry ordered by ticker, so a rescan only shows real changes.
    """
    ordered = sorted(rows, key=lambda row: row["Ticker"])
    atomic_write_rows(
        _db._safe_db_join(DELISTED_STOCKS_FILE), _COLUMNS, escape_csv_text_rows(ordered)
    )
