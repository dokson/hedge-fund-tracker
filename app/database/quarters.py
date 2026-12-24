"""
Quarter discovery and 13F / fund-data loaders.

Reads shared constants and path helpers from the package core via
``import app.database as _db`` so ``DB_FOLDER`` monkeypatching in tests is
honoured at call time.
"""

import csv
from collections.abc import Mapping
from os.path import normcase
from pathlib import Path

import pandas as pd

import app.database as _db
from app.database.locks import file_lock
from app.patterns import QUARTER_RE
from app.utils.logger import get_logger, log_safe
from app.utils.strings import get_quarter

logger = get_logger(__name__)

__all__ = [
    "count_funds_in_quarter",
    "filings_by_quarter",
    "get_all_quarter_files",
    "get_all_quarters",
    "get_funds_missing_quarters",
    "get_last_quarter",
    "get_last_quarter_for_fund",
    "get_most_recent_quarter",
    "get_quarters_for_fund",
    "load_fund_data",
    "load_fund_holdings",
    "load_hedge_funds",
    "load_non_quarterly_data",
    "load_quarterly_data",
    "non_quarterly_path",
    "nq_position_key",
    "read_non_quarterly_rows",
    "save_comparison",
    "save_non_quarterly_filings",
    "write_non_quarterly_filings",
    "MIN_QUARTER_COVERAGE",
    "last_usable_quarter",
]


def get_all_quarters() -> list[str]:
    """
    Returns a sorted (descending order) list of all quarter directories (e.g., '2025Q1')
    found in the specified database folder.

    Returns:
        list: A list of strings, each representing a quarter directory name.
    """
    return sorted(
        [
            path.name
            for path in _db._get_db_root().iterdir()
            if path.is_dir() and QUARTER_RE.match(path.name)
        ],
        reverse=True,
    )


MIN_QUARTER_COVERAGE = 0.5


def last_usable_quarter(filings_per_quarter: Mapping[str, int]) -> str | None:
    """
    Pick the newest quarter with enough filings to be analysed.

    A quarter is usable when it holds at least `MIN_QUARTER_COVERAGE` of the filings of the last
    usable quarter before it, so a half-filed quarter stays out of the default views while an
    incomplete one never becomes the baseline. The oldest quarter is always usable.

    Args:
        filings_per_quarter: Number of fund filings keyed by quarter (e.g., '2025Q1').

    Returns:
        str | None: The newest usable quarter, or None when there are no quarters.
    """
    usable: str | None = None
    baseline = 0
    for quarter, count in sorted(filings_per_quarter.items()):
        if usable is None or count >= MIN_QUARTER_COVERAGE * baseline:
            usable, baseline = quarter, count
    return usable


def get_last_quarter() -> str:
    """
    Return the newest quarter with enough filings to be analysed (see `last_usable_quarter`).

    Returns:
        str: The quarter string (e.g., '2025Q1').

    Raises:
        IndexError: If the database has no quarter folders.
    """
    usable = last_usable_quarter({q: count_funds_in_quarter(q) for q in get_all_quarters()})
    if usable is None:
        raise IndexError("No quarter folders in the database")
    return usable


def count_funds_in_quarter(quarter: str) -> int:
    """
    Counts the number of fund filings for a given quarter.

    Args:
        quarter (str): The quarter to count files for (e.g., '2025Q1').

    Returns:
        int: The number of funds with filings in the specified quarter.
    """
    return len(get_all_quarter_files(quarter))


def filings_by_quarter() -> dict[str, set[str]]:
    """
    Snapshot the fund names on disk, newest quarter first, for a batch of lookups.
    """
    return {
        quarter: {
            normcase(Path(path).stem.replace("_", " ")) for path in get_all_quarter_files(quarter)
        }
        for quarter in get_all_quarters()
    }


def get_last_quarter_for_fund(
    fund_name: str, filings: Mapping[str, set[str]] | None = None
) -> str | None:
    """
    Finds the most recent quarter for which a given fund has a filing.

    Args:
        fund_name (str): The name of the fund.

    Returns:
        str | None: The most recent quarter string (e.g., '2025Q1'), or None if no filing is found.
    """
    if filings is not None:
        name = normcase(fund_name.replace("_", " "))
        return next((q for q, funds in filings.items() if name in funds), None)
    quarters = get_quarters_for_fund(fund_name)
    return quarters[0] if quarters else None


def get_quarters_for_fund(fund_name: str) -> list[str]:
    """
    Returns a sorted list (descending) of all quarters where a given fund has data.

    Args:
        fund_name (str): The name of the fund.

    Returns:
        list: A list of quarter strings (e.g., ['2025Q1', '2024Q4']).
    """
    fund_filename = f"{fund_name.replace(' ', '_')}.csv"
    return [
        quarter
        for quarter in get_all_quarters()
        if _db._safe_db_join(quarter, fund_filename).exists()
    ]


def get_most_recent_quarter(ticker: str) -> str | None:
    """
    Finds the most recent quarter (within the last two available) for which a given ticker has data.

    This function iterates through the last two available quarters in descending order.
    It checks all filing files in each quarter to see if any of them contain the given ticker.
    If not found, it checks the most recent non-quarterly filings (13D/G, Form 4) for IPOs.

    Args:
        ticker (str): The stock ticker to search for.

    Returns:
        str | None: The most recent quarter string (e.g., '2025Q1'), or None if no recent data is found for the ticker.
    """
    for quarter in get_all_quarters()[:2]:
        for file_path in get_all_quarter_files(quarter):
            # Read Tickers in chunks for memory efficiency on large files.
            # `with` closes the reader's file handle even on the early return.
            with pd.read_csv(
                file_path, usecols=["Ticker"], dtype={"Ticker": str}, chunksize=10000
            ) as reader:
                for chunk in reader:
                    if ticker in chunk["Ticker"].values:
                        return quarter

    # Check non-quarterly data for IPOs or recent additions
    non_quarterly = load_non_quarterly_data()
    if not non_quarterly.empty and ticker in non_quarterly["Ticker"].values:
        return get_last_quarter()

    return None


def get_all_quarter_files(quarter: str) -> list[str]:
    """
    Returns a list of full paths for all .csv files within a given quarter directory.

    Args:
        quarter (str): The quarter in 'YYYYQN' format.

    Returns:
        list: The list of each .csv file in the quarter folder, or an empty list if the directory does not exist.
    """
    try:
        quarter_dir = _db._safe_db_join(quarter)
        if not quarter_dir.is_dir():
            return []
        return [str(file_path) for file_path in quarter_dir.glob("*.csv")]
    except ValueError:
        return []


_QUARTER_COLUMNS = [
    "CUSIP",
    "Ticker",
    "Company",
    "Shares",
    "Delta_Shares",
    "Value",
    "Delta_Value",
    "Delta",
    "Portfolio%",
    "Fund",
]


def load_fund_data(
    fund: str, quarter: str, *, register: pd.DataFrame | None = None
) -> pd.DataFrame:
    """
    Loads 13F data for a specific fund and quarter, with the filing register's
    restated figures applied on top (see app.database.filing_anomalies).

    Args:
        fund (str): The name of the fund.
        quarter (str): The quarter in 'YYYYQN' format.

    Returns:
        pd.DataFrame: A DataFrame containing the fund's holdings for that quarter, or an empty DataFrame if not found.
    """
    fund_filename = f"{fund.replace(' ', '_')}.csv"
    try:
        filepath = _db._safe_db_join(quarter, fund_filename)
        if not filepath.exists():
            return pd.DataFrame(columns=_QUARTER_COLUMNS)
        df = pd.read_csv(filepath)
        df["Fund"] = fund
        holdings = df[df["CUSIP"] != "Total"]
    except OSError, ValueError, KeyError:
        logger.error("Could not read 13F for %s", log_safe(fund), exc_info=True)
        return pd.DataFrame(columns=_QUARTER_COLUMNS)

    from app.database.filing_anomalies import apply_restatements

    return apply_restatements(holdings, quarter, register)


def load_fund_holdings(
    fund: str, quarter: str, *, register: pd.DataFrame | None = None
) -> pd.DataFrame:
    """
    Loads and cleans holdings data for a specific fund and quarter.
    This includes converting 'Value' and 'Shares' to numeric and calculating 'Reported_Price'.

    Args:
        fund (str): The name of the fund.
        quarter (str): The quarter in 'YYYYQN' format.

    Returns:
        pd.DataFrame: A cleaned DataFrame with numeric 'Shares', 'Value', and 'Reported_Price'.
    """
    from app.utils.pd import get_numeric_series

    df = load_fund_data(fund, quarter, register=register)
    if df.empty:
        return df

    # Clean numeric columns
    df["Shares"] = pd.to_numeric(df["Shares"], errors="coerce").fillna(0)
    if "Value" in df.columns:
        df["Value"] = get_numeric_series(df["Value"]).fillna(0)

    # Calculate price per share from the report
    df["Reported_Price"] = (df["Value"] / df["Shares"]).where(df["Shares"] > 0, 0.0)

    return df


def load_hedge_funds(filepath: str | None = None) -> list:
    """
    Loads hedge funds from file (hedge_funds.csv).

    Default path is resolved at call time against the current DB_FOLDER, so
    tests that patch DB_FOLDER see the override without having to pass the
    filepath explicitly.
    """
    if filepath is None:
        filepath = str(Path(_db.DB_FOLDER) / _db.HEDGE_FUNDS_FILE)
    try:
        df = pd.read_csv(filepath, dtype={"CIK": str, "CIKs": str}, keep_default_na=False)
        return df.to_dict("records")
    except Exception:
        logger.error("while reading '%s'", filepath, exc_info=True)
        return []


def nq_position_key(df: pd.DataFrame) -> pd.Series:
    """
    Returns the identity of each non-quarterly row's position: its ticker when
    resolved, else its CUSIP, else a key unique to the row, so unresolved rows
    never collapse into one another on an empty ticker.
    """
    ticker = df["Ticker"].fillna("").astype(str).str.strip()
    cusip = df["CUSIP"].fillna("").astype(str).str.strip()
    row_key = pd.Series("ROW:" + df.index.astype(str), index=df.index)
    return ("TICKER:" + ticker).where(ticker != "", ("CUSIP:" + cusip).where(cusip != "", row_key))


def non_quarterly_path() -> str:
    """
    Returns the path of the non-quarterly filings CSV in the current database folder.
    """
    return str(Path(_db.DB_FOLDER) / _db.LATEST_SCHEDULE_FILINGS_FILE)


def read_non_quarterly_rows(filepath: str) -> pd.DataFrame:
    """
    Reads every saved non-quarterly row. A missing file is empty; any other read
    failure raises, so callers can tell "nothing saved" from "could not read".
    """
    if not Path(filepath).exists():
        return pd.DataFrame()
    return pd.read_csv(filepath, dtype={"Fund": str, "CUSIP": str}, keep_default_na=False)


def load_non_quarterly_data(filepath: str | None = None, latest_only: bool = True) -> pd.DataFrame:
    """
    Loads the non-quarterly (13D/G and 4) filings from the CSV file.

    With latest_only (the default) only the most recent row of each fund's
    position is kept (see nq_position_key); otherwise every saved row is returned.
    """
    if filepath is None:
        filepath = non_quarterly_path()
    try:
        df = pd.read_csv(filepath, dtype={"Fund": str, "CUSIP": str}, keep_default_na=False)
        if not latest_only:
            return df
        df = df.sort_values(by=["Date", "Filing_Date"], ascending=False)
        return df[~df.assign(_Key=nq_position_key(df)).duplicated(subset=["Fund", "_Key"])]
    except FileNotFoundError:
        pass
    except OSError, ValueError, KeyError:
        logger.error("while reading schedule filings from '%s'", log_safe(filepath), exc_info=True)
    return pd.DataFrame(
        columns=[
            "Fund",
            "CUSIP",
            "Ticker",
            "Company",
            "Shares",
            "Value",
            "Avg_Price",
            "Date",
            "Filing_Date",
        ]
    )


def load_quarterly_data(quarter: str) -> pd.DataFrame:
    """
    Loads all fund comparison data for a given quarter (e.g., '2025Q1'), with the
    filing register's restated figures applied on top.

    Args:
        quarter (str): The quarter in 'YYYYQN' format.

    Returns:
        pd.DataFrame: A concatenated DataFrame of all fund data for the quarter
    """
    all_fund_data = []

    for file_path in get_all_quarter_files(quarter):
        try:
            fund_df = pd.read_csv(file_path)
            fund_df["Fund"] = Path(file_path).stem.replace("_", " ")
            all_fund_data.append(fund_df[fund_df["CUSIP"] != "Total"])
        except OSError, ValueError, KeyError:
            # One malformed/locked fund file shouldn't abort the whole quarter.
            logger.error("while reading quarterly file '%s'", log_safe(file_path), exc_info=True)

    if not all_fund_data:
        # No (readable) fund files for this quarter — pd.concat([]) would raise.
        return pd.DataFrame(columns=_QUARTER_COLUMNS)
    from app.database.filing_anomalies import apply_restatements

    return apply_restatements(pd.concat(all_fund_data, ignore_index=True), quarter)


def save_comparison(comparison_dataframe: pd.DataFrame, date: str, fund_name: str) -> None:
    """
    Saves a fund's quarterly holdings comparison to a dedicated CSV file.

    The file is placed in a subdirectory named after the quarter (e.g., '2023Q4'),
    and the filename is derived from the fund's name.

    Args:
        comparison_dataframe (pd.DataFrame): The DataFrame containing the fund's holdings.
        date (str or datetime): A date used to determine the correct quarter folder.
        fund_name (str): The name of the fund, used for the filename.
    """
    from app.utils.pd import atomic_to_csv, escape_csv_text_columns

    quarter_name = get_quarter(date)
    quarter_folder = _db._safe_db_join(quarter_name)
    quarter_folder.mkdir(parents=True, exist_ok=True)

    filename = _db._safe_db_join(quarter_name, f"{fund_name.replace(' ', '_')}.csv")
    with file_lock(filename):
        atomic_to_csv(escape_csv_text_columns(comparison_dataframe), filename, index=False)
    logger.success("Created %s", log_safe(str(filename), max_len=200))


def write_non_quarterly_filings(schedule_filings: list, filepath: str) -> None:
    """
    Combines the schedule filing DataFrames and atomically rewrites ``filepath``.

    Takes no lock and raises on failure: the caller must hold ``file_lock(filepath)``
    (the per-path thread lock is not reentrant, so this is the writer to nest under it).
    """
    if not schedule_filings:
        logger.info("No schedule filings found to process.")
        return

    from app.utils.pd import atomic_to_csv, escape_csv_text_columns

    combined_schedules_df = pd.concat(schedule_filings, ignore_index=True)
    combined_schedules_df = combined_schedules_df.sort_values(
        by=["Date", "Filing_Date", "Fund", "Ticker"],
        ascending=[False, False, True, True],
    )
    atomic_to_csv(
        escape_csv_text_columns(combined_schedules_df),
        filepath,
        index=False,
        quoting=csv.QUOTE_ALL,
    )
    logger.success("Latest schedule filings saved to %s", filepath)


def save_non_quarterly_filings(schedule_filings: list, filepath: str | None = None) -> None:
    """
    Combines the list of schedule filing DataFrames and saves them to a single CSV file.
    """
    if filepath is None:
        filepath = non_quarterly_path()
    try:
        with file_lock(filepath):
            write_non_quarterly_filings(schedule_filings, filepath)
    except Exception:
        logger.error(
            "An error occurred while saving latest schedule filings to '%s'",
            filepath,
            exc_info=True,
        )


def get_funds_missing_quarters() -> dict[str, list[str]]:
    """
    Identifies funds that are missing data for one or more available quarters.

    Returns:
        dict: A dictionary mapping fund names to a list of missing quarters.
    """
    filings = filings_by_quarter()
    missing_data_funds = {}
    for fund in _db.load_hedge_funds():
        fund_name = fund["Fund"]
        name = normcase(fund_name.replace("_", " "))
        missing = [q for q in reversed(filings) if name not in filings[q]]
        if missing:
            missing_data_funds[fund_name] = missing

    return missing_data_funds
