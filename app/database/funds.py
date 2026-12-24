"""
Hedge-fund management: add/delete/restore and the hedge_funds / excluded CSVs.

Shared constants/helpers and quarter discovery come from the package core via
``import app.database as _db`` (call-time access honours ``DB_FOLDER``
monkeypatching in tests).
"""

import csv
from pathlib import Path

import pandas as pd

import app.database as _db
from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)

__all__ = [
    "delete_fund_from_database",
    "load_excluded_hedge_funds",
    "restore_fund_to_database",
    "sort_excluded_hedge_funds",
    "sort_hedge_funds",
]


def _sort_funds(filepath: str | Path, pinned: int = 0) -> None:
    """
    Alphabetize funds after any curated prefix, leaving ties in their original order.
    """
    try:
        from app.utils.pd import atomic_to_csv

        df = pd.read_csv(filepath, dtype=str, keep_default_na=False).fillna("")
        tail = df.iloc[pinned:].sort_values(by="Fund", key=lambda s: s.str.lower(), kind="stable")
        result = pd.concat([df.iloc[:pinned], tail]) if pinned else tail
        atomic_to_csv(result, filepath, index=False, quoting=csv.QUOTE_ALL)
    except Exception:
        logger.error("An error occurred while processing file '%s'", filepath, exc_info=True)


def sort_hedge_funds(filepath: str | None = None) -> None:
    """
    Sort the active funds alphabetically.
    """
    _sort_funds(filepath if filepath is not None else Path(_db.DB_FOLDER) / _db.HEDGE_FUNDS_FILE)


def sort_excluded_hedge_funds(filepath: str | None = None) -> None:
    """
    Keep the README's most popular funds first and alphabetize the rest.
    """
    from app.utils.readme import README_DISPLAY_LIMIT

    if filepath is None:
        filepath = str(Path(_db.DB_FOLDER) / _db.EXCLUDED_HEDGE_FUNDS_FILE)
    _sort_funds(filepath, README_DISPLAY_LIMIT)


def _move_fund(name: str, source: str, destination: str) -> bool:
    """
    Write the destination first so a failed removal can be retried without losing the fund.
    """
    source_path = Path(_db.DB_FOLDER) / source
    target_path = Path(_db.DB_FOLDER) / destination
    if source == _db.EXCLUDED_HEDGE_FUNDS_FILE and not source_path.exists():
        logger.error("'%s' not found.", source)
        return False

    try:
        from app.utils.pd import atomic_to_csv

        funds = pd.read_csv(source_path, dtype=str, keep_default_na=False)
        match = funds["Fund"] == name
        moving = funds[match]
        if moving.empty:
            logger.error("Fund '%s' not found in %s", log_safe(name), source)
            return False

        target = moving
        if target_path.exists():
            current = pd.read_csv(target_path, dtype=str, keep_default_na=False)
            existing = current[current["Fund"] == name]
            if existing.empty:
                target = pd.concat([current, moving], ignore_index=True)
            elif existing.to_dict("records") == moving.to_dict("records"):
                target = None
            else:
                raise ValueError(f"Conflicting record for '{log_safe(name)}' in {destination}")

        if target is not None:
            restoring = destination == _db.HEDGE_FUNDS_FILE
            if restoring:
                target = target.sort_values(
                    by="Fund", key=lambda s: s.str.casefold(), kind="stable"
                )
            atomic_to_csv(target, target_path, index=False, quoting=csv.QUOTE_ALL)
            suffix = " (alphabetical order)" if restoring else ""
            logger.info("  - Added '%s' to %s%s", log_safe(name), destination, suffix)

        atomic_to_csv(funds[~match], source_path, index=False, quoting=csv.QUOTE_ALL)
        logger.info("  - Removed '%s' from %s", log_safe(name), source)
    except Exception:
        logger.error("updating CSV files", exc_info=True)
        return False
    return True


def delete_fund_from_database(fund_info: dict) -> None:
    """
    Deletes a hedge fund from the database.

    This function:
    1. Moves the fund record from hedge_funds.csv to excluded_hedge_funds.csv.
    2. Only once that move succeeded, removes all quarterly filing files for the fund.

    Args:
        fund_info (dict): A dictionary containing fund information ('Fund', 'CIK', ...).
    """
    fund_name = fund_info.get("Fund")
    if not fund_name:
        logger.error("Fund name is missing.")
        return

    logger.info("Deleting '%s' from database...", log_safe(fund_name))

    if not _move_fund(fund_name, _db.HEDGE_FUNDS_FILE, _db.EXCLUDED_HEDGE_FUNDS_FILE):
        return

    fund_filename = f"{fund_name.replace(' ', '_')}.csv"
    for quarter in _db.get_all_quarters():
        try:
            filepath = _db._safe_db_join(quarter, fund_filename)
            if filepath.exists():
                filepath.unlink()
                logger.info("  - Deleted: %s/%s", quarter, log_safe(fund_filename))
        except Exception:
            logger.error("  - Error deleting record in %s", quarter, exc_info=True)

    logger.success("Deletion of '%s' completed.", log_safe(fund_name))


def load_excluded_hedge_funds() -> list:
    """
    Loads excluded hedge funds from excluded_hedge_funds.csv as a list of dicts.
    """
    filepath = Path(_db.DB_FOLDER) / _db.EXCLUDED_HEDGE_FUNDS_FILE
    if not filepath.exists():
        return []
    try:
        df = pd.read_csv(filepath, dtype={"CIK": str, "CIKs": str}, keep_default_na=False)
        return df.to_dict("records")
    except Exception:
        logger.error("while reading '%s'", filepath, exc_info=True)
        return []


def restore_fund_to_database(fund_info: dict) -> None:
    """
    Restores a hedge fund: moves its record from excluded_hedge_funds.csv back to hedge_funds.csv.
    """
    fund_name = fund_info.get("Fund")
    if not fund_name:
        logger.error("Fund name is missing.")
        return

    logger.info("Restoring '%s' to active hedge funds...", log_safe(fund_name))
    if _move_fund(fund_name, _db.EXCLUDED_HEDGE_FUNDS_FILE, _db.HEDGE_FUNDS_FILE):
        logger.success("Restoration of '%s' completed.", log_safe(fund_name))
