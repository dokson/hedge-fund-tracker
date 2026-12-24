"""
Persistence for the detected stock-split registry (``splits.csv``).

The registry is small and hand-inspectable on purpose: a split restates every
holder's share count for a quarter, so a wrong entry is worth catching by eye,
and a missed one is worth adding by hand.
"""

import csv

import pandas as pd

import app.database as _db
from app.database import SPLITS_FILE
from app.utils.logger import get_logger
from app.utils.pd import atomic_to_csv

logger = get_logger(__name__)

__all__ = [
    "add_split_factors",
    "load_split_factors",
    "save_split_factors",
]

_COLUMNS = ["Quarter", "Date", "CUSIP", "Ticker", "Factor"]


def _load_registry(*, strict: bool = False) -> pd.DataFrame:
    """
    Read the registry, empty when absent. Writers require a readable existing registry.
    """
    filepath = _db._safe_db_join(SPLITS_FILE)
    try:
        frame = pd.read_csv(filepath, dtype={"Quarter": str, "CUSIP": str, "Ticker": str})
    except FileNotFoundError:
        return pd.DataFrame(columns=_COLUMNS)
    except OSError, pd.errors.ParserError, pd.errors.EmptyDataError:
        if strict:
            raise
        logger.error("while reading the split registry '%s'", SPLITS_FILE, exc_info=True)
        return pd.DataFrame(columns=_COLUMNS)
    if strict and not {"Quarter", "CUSIP", "Factor"}.issubset(frame.columns):
        raise ValueError("Missing split registry key or factor columns")
    return frame


def load_split_factors() -> dict[str, dict[str, float]]:
    """
    Loads the split registry as quarter -> CUSIP -> factor, empty when no
    registry has been generated yet.
    """
    registry = _load_registry()
    if registry.empty:
        return {}

    factors: dict[str, dict[str, float]] = {}
    for quarter, cusip, factor in zip(
        registry["Quarter"], registry["CUSIP"], registry["Factor"], strict=True
    ):
        factors.setdefault(str(quarter), {})[str(cusip)] = float(factor)
    return factors


def save_split_factors(splits: list[dict[str, object]], replacing: list[str] | None = None) -> None:
    """
    Writes the split registry, ordered by quarter then CUSIP so regenerating it
    leaves the committed file's history append-only.

    ``replacing`` names the quarters this call rescanned: their rows are
    dropped and every other quarter is carried over. Omit it to rewrite all.
    """
    fresh = pd.DataFrame(splits, columns=_COLUMNS)

    if replacing is not None:
        kept = _load_registry(strict=True)
        if not kept.empty:
            kept = kept[~kept["Quarter"].isin(replacing)]
            fresh = pd.concat([kept, fresh], ignore_index=True)

    _write_registry(fresh)


def add_split_factors(splits: list[dict[str, object]]) -> None:
    """
    Adds the splits of a partial scan to the registry, replacing the rows of the
    same quarter and CUSIP and carrying every other row over.
    """
    if not splits:
        return
    merged = pd.concat(
        [_load_registry(strict=True), pd.DataFrame(splits, columns=_COLUMNS)], ignore_index=True
    )
    _write_registry(merged.drop_duplicates(subset=["Quarter", "CUSIP"], keep="last"))


def _write_registry(registry: pd.DataFrame) -> None:
    """
    Writes the registry ordered by quarter then CUSIP.
    """
    registry = registry.sort_values(["Quarter", "CUSIP"], kind="stable")
    atomic_to_csv(registry, _db._safe_db_join(SPLITS_FILE), index=False, quoting=csv.QUOTE_ALL)
