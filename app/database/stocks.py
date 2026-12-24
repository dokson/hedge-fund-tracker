"""
stocks.csv CRUD, the cross-process stocks lock, and ticker-change cascades.

Shared constants/helpers and quarter loaders come from the package core via
``import app.database as _db`` (call-time access honours ``DB_FOLDER``
monkeypatching in tests).
"""

import csv
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import pandas as pd

import app.database as _db
from app.database.locks import file_lock, held_thread_lock, lock_file
from app.utils.logger import get_logger, log_safe
from app.utils.strings import escape_csv_formula

logger = get_logger(__name__)


STOCK_COLUMNS = ["CUSIP", "Ticker", "Company", "Industry", "Listing"]


def _write_rows(
    path: Path,
    fieldnames: Sequence[str],
    rows: list[dict],
    *,
    quote_all: bool = True,
) -> None:
    """
    Formula-escapes the free-text fields and writes the rows atomically.

    Args:
        path: Destination CSV path.
        fieldnames: DictWriter header order.
        rows: The records to write.
        quote_all: Quote every field (default, matching stocks.csv / non_quarterly.csv);
            pass False for files written elsewhere with pandas defaults (quarterly funds).
    """
    from app.utils.pd import atomic_write_rows, escape_csv_text_rows

    atomic_write_rows(path, fieldnames, escape_csv_text_rows(rows), quote_all=quote_all)


__all__ = [
    "clean_stocks",
    "load_sector_hierarchy",
    "load_stocks",
    "save_stock",
    "sort_stocks",
    "stocks_lock",
    "update_non_quarterly_filings",
    "update_quarterly_filings",
    "update_ticker",
    "save_listings",
    "update_ticker_for_cusip",
]


def load_sector_hierarchy(filepath: str | None = None) -> pd.DataFrame:
    """
    Loads the Yahoo Finance sector → industry hierarchy from the CSV file.

    The hierarchy maps each Industry to its parent Sector. It is used to derive
    the Sector for any stock by joining on the Industry column of stocks.csv.
    """
    if filepath is None:
        filepath = str(Path(_db.DB_FOLDER) / _db.SECTOR_HIERARCHY_FILE)
    try:
        return pd.read_csv(filepath, dtype=str, keep_default_na=False)
    except Exception:
        logger.error("while reading sector hierarchy from '%s'", filepath, exc_info=True)
        return pd.DataFrame()


@lru_cache(maxsize=8)
def _load_stocks_cached(filepath: str, _mtime_ns: int, _size: int) -> pd.DataFrame:
    """
    Parse the stocks CSV, keyed by path, modification time and size.

    `_mtime_ns` and `_size` are cache-key only. mtime alone is not enough:
    its filesystem resolution can be coarser than the interval between rapid
    successive writes (e.g. concurrent appends), so the size is included to
    force a re-read whenever the byte count changes even within one mtime
    tick. Callers receive copies (see load_stocks).
    """
    df = pd.read_csv(filepath, dtype=str, keep_default_na=False)
    for column in STOCK_COLUMNS[3:]:
        if column not in df.columns:
            df[column] = ""
    return df.set_index("CUSIP")


def load_stocks(filepath: str | None = None) -> pd.DataFrame:
    """
    Loads the stock master data (see ``STOCK_COLUMNS``) from the CSV file.

    The parse is cached and invalidated by the file's modification time, so the
    repeated reads inside aggregation loops don't re-parse the CSV each call. A
    fresh copy is returned every time, so callers may mutate it freely.

    The Sector is intentionally not stored here — it is derivable by joining the
    `Industry` column against `database/sector_hierarchy.csv`. Legacy CSVs missing
    the Industry or Listing column are backfilled with empty strings so callers always see
    the full schema.
    """
    if filepath is None:
        filepath = str(Path(_db.DB_FOLDER) / _db.STOCKS_FILE)
    try:
        stat = Path(filepath).stat()
        return _load_stocks_cached(filepath, stat.st_mtime_ns, stat.st_size).copy()
    except Exception:
        logger.error("while reading stocks file from '%s'", filepath, exc_info=True)
        return pd.DataFrame()


def _clear_load_stocks_cache() -> None:
    """
    Drop the cached stocks parse (used by tests and after bulk rewrites).
    """
    _load_stocks_cached.cache_clear()


load_stocks.cache_clear = _clear_load_stocks_cache


@contextmanager
def stocks_lock(timeout: float = 30):
    """
    Synchronize access to stocks.csv across both threads (in-process) and
    processes (cross-process).

    Same-process threads serialize on a module-level threading.Lock first,
    which is fair and instantaneous. Cross-process callers then contend on a
    .lock file via O_CREAT|O_EXCL with bounded retry. Without the in-process
    lock, sibling threads on Windows can starve waiting for the lock-file
    creation/removal cycle to settle.
    """
    with (
        held_thread_lock(_db._stocks_thread_lock, timeout, _db.STOCKS_FILE),
        lock_file(Path(_db.DB_FOLDER) / _db.STOCKS_FILE, timeout),
    ):
        yield


def save_stock(
    cusip: str,
    ticker: str,
    company: str,
    industry: str = "",
) -> None:
    """
    Appends a new stock record to the master stocks CSV file.

    This function appends a new row while ensuring no duplicates are created.
    It uses a lock and then re-checks if the CUSIP exists (Double-Checked Locking).

    Args:
        cusip (str): The CUSIP identifier of the stock.
        ticker (str): The stock ticker symbol.
        company (str): The name of the company.
        industry (str): Yahoo Finance industry classification (default empty).
            The Sector is not stored — derive it via database/sector_hierarchy.csv.
    """
    try:
        from app.stocks.utils.identifiers import normalize_company_name

        company = normalize_company_name(company)
        with stocks_lock():
            # Double-checked locking: re-check after acquiring the lock.
            stocks_df = load_stocks()
            if not stocks_df.empty and cusip in stocks_df.index:
                return

            stocks_path = Path(_db.DB_FOLDER) / _db.STOCKS_FILE
            # A headerless first row would be parsed as the header by every
            # subsequent read, poisoning the whole file.
            write_header = not stocks_path.exists() or stocks_path.stat().st_size == 0
            columns = STOCK_COLUMNS
            if not write_header:
                # An older database can lack a column: a longer row would make it unreadable.
                with stocks_path.open(newline="", encoding="utf-8") as stocks_file:
                    columns = next(csv.reader(stocks_file))
            with stocks_path.open("a", newline="", encoding="utf-8") as stocks_file:
                writer = csv.DictWriter(
                    stocks_file,
                    columns,
                    extrasaction="ignore",
                    quoting=csv.QUOTE_ALL,
                    lineterminator="\n",
                )
                if write_header:
                    writer.writeheader()
                # Listing stays blank: the next delisting check fills in where it trades.
                writer.writerow(
                    {
                        "CUSIP": cusip.strip(),
                        "Ticker": ticker.strip(),
                        "Company": escape_csv_formula(company.strip()),
                        "Industry": escape_csv_formula(industry.strip()),
                    }
                )
    except Exception:
        logger.error("An error occurred while writing to '%s'", _db.STOCKS_FILE, exc_info=True)


def clean_stocks(filepath: str | None = None) -> None:
    """
    Identifies and removes orphan CUSIPs from the master stocks CSV file.
    An orphan CUSIP is one that exists in stocks.csv but not in any filing (quarterly or non-quarterly),
    belongs to a ticker that has more than one CUSIP entry, and is not equity-style.

    Retired equity CUSIPs stay: a regenerate compares the oldest saved quarter against the
    unsaved filing before it, where only that row lets the CUSIP change be linked, and the
    providers can no longer resolve a retired CUSIP.
    """
    if filepath is None:
        filepath = str(Path(_db.DB_FOLDER) / _db.STOCKS_FILE)
    try:
        from app.stocks.utils.identifiers import is_equity_cusip

        stocks_df = load_stocks().reset_index()
        if stocks_df.empty:
            return

        all_stock_cusips = set(stocks_df["CUSIP"])
        all_filing_cusips: set[str] = set()

        # Stream usecols=["CUSIP"] in parallel instead of loading full fund CSVs —
        # this used to read every column of ~600 files just to extract CUSIP.
        def _cusips_from_file(file_path: str) -> set[str]:
            """
            Returns the CUSIPs held in one fund file, excluding the Total row.
            """
            cusips = pd.read_csv(file_path, usecols=["CUSIP"], dtype=str)["CUSIP"]
            return {c for c in cusips.dropna() if c != "Total"}

        all_files = [
            file_path
            for quarter in _db.get_all_quarters()
            for file_path in _db.get_all_quarter_files(quarter)
        ]
        with ThreadPoolExecutor(max_workers=min(16, max(4, len(all_files)))) as pool:
            for partial in pool.map(_cusips_from_file, all_files):
                all_filing_cusips.update(partial)

        non_quarterly = _db.load_non_quarterly_data()
        if not non_quarterly.empty:
            all_filing_cusips.update(non_quarterly["CUSIP"].dropna().unique())

        orphan_cusips = all_stock_cusips - all_filing_cusips

        if not orphan_cusips:
            return

        ticker_cusip_counts = stocks_df.groupby("Ticker")["CUSIP"].nunique()
        tickers_with_multiple_cusips = ticker_cusip_counts[ticker_cusip_counts > 1].index

        final_orphans_df = stocks_df[
            (stocks_df["CUSIP"].isin(orphan_cusips))
            & (stocks_df["Ticker"].isin(tickers_with_multiple_cusips))
            & ~stocks_df["CUSIP"].map(is_equity_cusip)
        ]

        if final_orphans_df.empty:
            return

        logger.info("Found %d orphan CUSIPs to remove:", len(final_orphans_df), emoji="🧹")
        for _, row in final_orphans_df.iterrows():
            logger.info(
                "  - %s (%s): %s",
                log_safe(row["CUSIP"]),
                log_safe(row["Ticker"]),
                log_safe(row["Company"]),
            )

        orphan_cusips_to_remove = set(final_orphans_df["CUSIP"])

        from app.utils.pd import atomic_to_csv

        with stocks_lock():
            current_stocks_df = pd.read_csv(filepath, dtype=str, keep_default_na=False).fillna("")
            cleaned_df = current_stocks_df[
                ~current_stocks_df["CUSIP"].isin(orphan_cusips_to_remove)
            ]
            atomic_to_csv(cleaned_df, filepath, index=False, quoting=csv.QUOTE_ALL)
            logger.success(
                "Removed %d orphan CUSIPs from %s.", len(orphan_cusips_to_remove), _db.STOCKS_FILE
            )

    except Exception:
        logger.error("An error occurred while removing orphan CUSIPs", exc_info=True)


def save_listings(listings: dict[str, str]) -> None:
    """
    Sets the ``Listing`` of every row: where its ticker trades today, as TradingView spells it
    ("NYSE:DOW"), because its chart can show another company when given the ticker alone. Blank
    for a ticker without a known market.
    """
    from app.utils.pd import atomic_to_csv

    path = Path(_db.DB_FOLDER) / _db.STOCKS_FILE
    with stocks_lock():
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        df["Listing"] = df["Ticker"].map(listings).fillna("")
        atomic_to_csv(df[STOCK_COLUMNS], path, index=False, quoting=csv.QUOTE_ALL)


def sort_stocks(filepath: str | None = None) -> None:
    """
    Reads, sorts, and overwrites the master stocks CSV file.

    This function ensures the stocks file is clean, sorted, and consistently formatted.
    It sorts entries primarily by 'Ticker' and secondarily by 'CUSIP'.
    Any duplicates are removed keeping 'CUSIP' as the primary key.
    """
    if filepath is None:
        filepath = str(Path(_db.DB_FOLDER) / _db.STOCKS_FILE)
    try:
        from app.utils.pd import atomic_to_csv

        with stocks_lock():
            df = pd.read_csv(filepath, dtype=str, keep_default_na=False).fillna("")
            df = df.drop_duplicates(subset=["CUSIP"], keep="first").sort_values(
                by=["Ticker", "CUSIP"]
            )
            atomic_to_csv(df, filepath, index=False, quoting=csv.QUOTE_ALL)
    except Exception:
        logger.error("An error occurred while processing file '%s'", filepath, exc_info=True)


def _retick_rows(
    path: Path, cusips: set[str], new_ticker: str
) -> tuple[list[str], list[dict], int]:
    """
    Reads a filing CSV and returns its header, its rows with the given CUSIPs
    switched to ``new_ticker``, and how many rows changed (0 when the file has
    no CUSIP/Ticker columns).
    """
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        if "CUSIP" not in fieldnames or "Ticker" not in fieldnames:
            return fieldnames, [], 0

        rows = []
        changed = 0
        for row in reader:
            if row["CUSIP"] in cusips:
                row["Ticker"] = new_ticker
                changed += 1
            rows.append(row)
    return fieldnames, rows, changed


def update_quarterly_filings(cusips: list[str], new_ticker: str) -> None:
    """
    Updates the ticker in all quarterly filing CSV files for the specified CUSIPs.

    Each affected file is re-read and rewritten under its ``file_lock``, so a
    concurrent writer of the same fund file cannot be clobbered.

    Args:
        cusips (list): List of CUSIPs to update.
        new_ticker (str): The new ticker to use.
    """
    targets = set(cusips)

    for quarter in _db.get_all_quarters():
        quarter_path = Path(_db.DB_FOLDER) / quarter

        if not quarter_path.exists():
            continue

        for csv_file in quarter_path.glob("*.csv"):
            try:
                # Unlocked pre-check: only files that hold a target CUSIP pay for the lock.
                if not _retick_rows(csv_file, targets, new_ticker)[2]:
                    continue

                with file_lock(csv_file):
                    fieldnames, rows, changed = _retick_rows(csv_file, targets, new_ticker)
                    if not changed:
                        continue
                    # quote_all=False: quarterly fund CSVs are written by
                    # save_comparison with pandas' default (minimal) quoting.
                    _write_rows(csv_file, fieldnames, rows, quote_all=False)
                logger.success("Updated %s/%s", quarter, csv_file.name)

            except Exception:
                logger.error("processing %s", log_safe(csv_file), exc_info=True)
                raise


def update_non_quarterly_filings(cusips: list[str], new_ticker: str) -> int:
    """
    Updates the ticker in the non_quarterly.csv file for the specified CUSIPs.

    The read-modify-write runs under the file's ``file_lock``.

    Args:
        cusips (list): List of CUSIPs to update.
        new_ticker (str): The new ticker to use.

    Returns:
        int: Number of rows updated.
    """
    nq_path = Path(_db.DB_FOLDER) / _db.LATEST_SCHEDULE_FILINGS_FILE
    if not nq_path.exists():
        return 0

    try:
        with file_lock(nq_path):
            fieldnames, rows, updated_count = _retick_rows(nq_path, set(cusips), new_ticker)
            if updated_count:
                _write_rows(nq_path, fieldnames, rows)

        if updated_count > 0:
            logger.success(
                "Updated %d row(s) in %s", updated_count, _db.LATEST_SCHEDULE_FILINGS_FILE
            )

    except Exception:
        logger.error("processing %s", _db.LATEST_SCHEDULE_FILINGS_FILE, exc_info=True)
        raise

    return updated_count


def _retick(
    column: str,
    old: str,
    new_ticker: str,
    new_company: str | None,
    new_industry: str | None = None,
) -> int:
    """
    Rename the matching rows' ticker everywhere, the master file last: a file that cannot be
    written raises with the old ticker still there, so the same call can finish it.
    """
    from app.backtest.price_cache import forget_prices
    from app.stocks.utils.identifiers import normalize_company_name

    stocks_path = Path(_db.DB_FOLDER) / _db.STOCKS_FILE
    company = normalize_company_name(new_company) if new_company else None
    with stocks_path.open(encoding="utf-8", newline="") as f:
        matching = [row for row in csv.DictReader(f) if row[column] == old]
    if not matching:
        logger.error("No stock with %s '%s'", column, log_safe(old))
        return 0
    for row in matching:
        logger.info(
            "  - CUSIP: %s, Company: %s, Old Ticker: %s -> New Ticker: %s",
            log_safe(row["CUSIP"]),
            log_safe(row["Company"]),
            log_safe(row["Ticker"]),
            log_safe(new_ticker),
        )

    cusips = [row["CUSIP"] for row in matching]
    update_quarterly_filings(cusips, new_ticker)
    update_non_quarterly_filings(cusips, new_ticker)

    with stocks_lock():
        with stocks_path.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            rows = list(reader)
        for row in rows:
            if row["CUSIP"] in cusips:
                row["Ticker"] = new_ticker
                row["Company"] = company or row["Company"]
                row["Industry"] = new_industry or row["Industry"]
                if "Listing" in row:
                    row["Listing"] = ""
        forget_prices({row["Ticker"] for row in matching} | {new_ticker})
        _write_rows(stocks_path, fieldnames, rows)
    return len(cusips)


def update_ticker_for_cusip(cusip: str, new_ticker: str, new_company: str | None = None) -> int:
    """
    Correct one CUSIP across the database and return the number of master rows updated.
    """
    return _retick("CUSIP", cusip, new_ticker, new_company)


def update_ticker(
    old_ticker: str,
    new_ticker: str,
    new_company: str | None = None,
    new_industry: str | None = None,
) -> int:
    """
    Rename every CUSIP using a ticker and return the number of master rows updated.
    """
    return _retick(
        "Ticker", old_ticker, new_ticker, new_company, new_industry
    )
