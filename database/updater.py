from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from typing import NamedTuple

import pandas as pd
from tabulate import tabulate

from app.analysis.non_quarterly import get_non_quarterly_filings_dataframe
from app.analysis.quarterly_report import generate_comparison
from app.analysis.splits import factors_between, unregistered_splits_for_quarter
from app.backtest.report import rebuild_strategy_performance
from app.database import (
    MIN_REFERENCE_DATE,
    clean_stocks,
    delete_fund_from_database,
    get_funds_missing_quarters,
    get_last_quarter,
    load_hedge_funds,
    load_split_factors,
    non_quarterly_path,
    read_non_quarterly_rows,
    restore_fund_to_database,
    save_comparison,
    sort_excluded_hedge_funds,
    sort_hedge_funds,
    sort_stocks,
    update_ticker,
    update_ticker_for_cusip,
    write_non_quarterly_filings,
)
from app.database.filing_anomalies import corrections_for
from app.database.locks import file_lock
from app.scraper.sec_scraper import (
    SubmissionSnapshot,
    complete_new_holdings,
    fetch_latest_two_13f_filings,
    fetch_non_quarterly_after_date,
    get_latest_13f_filing_date,
)
from app.scraper.xml_processor import xml_to_dataframe_13f
from app.utils.console import (
    horizontal_rule,
    print_centered,
    print_centered_table,
    select_excluded_fund,
    select_fund,
    select_period,
)
from app.utils.logger import get_logger, log_safe
from app.utils.metrics import NQ_FUNDS_CARRIED_OVER
from app.utils.readme import update_readme
from app.utils.strings import get_previous_quarter_end_date, get_quarter

logger = get_logger(__name__)

APP_NAME = "HEDGE FUND TRACKER - DATABASE UPDATER"
# Hard ceiling on the back-search through a fund's filing history, so a fund
# that never matches the target quarter can't loop indefinitely hammering EDGAR.
MAX_SEARCH_OFFSET = 20


class NqFetchOutcome(NamedTuple):
    """
    Result of a non-quarterly fetch run, for the GitHub Actions run summary.
    """

    funds: int
    rows_saved: int
    failed_funds: tuple[str, ...]
    saved: bool


def exit_app():
    """
    0. Exits the application (after maintenance operations).

    This function cleans orphan CUSIPs, sorts the stock master file, sorts the hedge funds files
    (preserving the curated top of excluded_hedge_funds.csv) and updates the README with the latest data.
    """
    clean_stocks()
    sort_stocks()
    sort_hedge_funds()
    sort_excluded_hedge_funds()
    update_readme()
    print("Bye! 👋 Exited.")
    return False


def process_fund(fund_info, offset=0, skip_old=False, *, snapshot=None) -> bool:
    """
    Fetches 13F filings for a single fund and generates a comparison report.

    This function retrieves the two most recent 13F filings for a given fund, accounting for an optional offset.
    It intelligently handles amendments by ensuring the comparison is made between two distinct reporting periods.
    The resulting comparison is then saved to the database.

    Args:
        fund_info (dict): A dictionary containing fund information, including 'CIK' and 'Fund' name.
        offset (int, optional): The number of filings to skip. Defaults to 0 (latest filing).

    Returns:
        bool: True when a comparison was saved.
    """
    cik = fund_info.get("CIK")
    fund_name = fund_info.get("Fund") or fund_info.get("CIK")
    snapshot = snapshot or SubmissionSnapshot()
    downloads = {}

    try:
        # Step 1: Fetch the primary filing for the given offset.
        while True:
            filings = fetch_latest_two_13f_filings(
                cik, offset, snapshot=snapshot, downloads=downloads
            )
            if not filings:
                return False

            latest_date = filings[0]["reference_date"]

            if skip_old and latest_date < MIN_REFERENCE_DATE:
                print(
                    f"⏩ {fund_name}: latest filing found at offset {offset} ({latest_date}) is before {MIN_REFERENCE_DATE[:4]}. Searching next..."
                )
                offset += 1
                continue
            break

        latest_filing = complete_new_holdings(
            cik, filings[0], snapshot=snapshot, downloads=downloads
        )
        dataframe_latest = xml_to_dataframe_13f(
            latest_filing["xml_content"],
            corrections=corrections_for(fund_name, get_quarter(latest_date)),
        )

        # Step 2: Find the filing for the immediately preceding quarter.
        # This loop skips amendments and ensures we are comparing against the correct previous period.
        previous_filing = filings[1] if len(filings) == 2 else None

        target_date = get_previous_quarter_end_date(latest_date)
        target_date_prev = get_previous_quarter_end_date(target_date)

        found_previous = None
        fallback_previous = None

        # Exhaustive search: prioritized target_date, fallback target_date_prev
        while previous_filing:
            ref_date = previous_filing["reference_date"]
            pub_date = previous_filing["date"]

            if ref_date == target_date:
                found_previous = previous_filing
                break

            if ref_date == target_date_prev and not fallback_previous:
                fallback_previous = previous_filing

            # Smart stop: if published date is already older than the fallback reporting date,
            # we can't possibly find a newer reporting period further down the list.
            if pub_date < target_date_prev:
                break

            offset += 1
            if offset > MAX_SEARCH_OFFSET:
                logger.warning(
                    "Incomplete 13F search for %s; skipping comparison.", log_safe(fund_name)
                )
                return False
            filings = fetch_latest_two_13f_filings(
                cik, offset, snapshot=snapshot, downloads=downloads
            )
            if filings is None:
                return False
            previous_filing = filings[1] if len(filings) == 2 else None

        previous_filing = found_previous or fallback_previous
        if previous_filing:
            previous_filing = complete_new_holdings(
                cik, previous_filing, snapshot=snapshot, downloads=downloads
            )

        previous_quarter = (
            get_quarter(previous_filing["reference_date"]) if previous_filing else None
        )
        dataframe_previous = (
            xml_to_dataframe_13f(
                previous_filing["xml_content"],
                corrections=corrections_for(fund_name, previous_quarter),
            )
            if previous_filing and previous_quarter
            else None
        )
        split_factors = factors_between(
            load_split_factors(), previous_quarter, get_quarter(latest_date)
        )
        dataframe_comparison = generate_comparison(
            dataframe_latest, dataframe_previous, split_factors
        )
        save_comparison(dataframe_comparison, latest_date, fund_name)
        return True
    except Exception:
        logger.error(
            "Could not update 13F for %s (CIK %s)",
            log_safe(fund_name),
            log_safe(cik),
            exc_info=True,
        )
        return False


def run_all_funds_report(*, snapshot: SubmissionSnapshot | None = None) -> int:
    """
    1. Generates and saves the latest 13F comparison reports for all known hedge funds.

    This function iterates through all funds listed in the database, processing them in parallel using a thread pool to fetch filings
    and generate quarterly comparison reports. Returns the number of comparisons saved.
    """
    hedge_funds = load_hedge_funds()
    total_funds = len(hedge_funds)
    print(f"Starting updating reports for all {total_funds} funds...")
    print("This will generate last vs previous quarter comparisons.")

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {
            executor.submit(
                copy_context().run, process_fund, fund, skip_old=True, snapshot=snapshot
            ): fund
            for fund in hedge_funds
        }

        reports_saved = 0
        for i, future in enumerate(as_completed(futures)):
            fund = futures[future]
            reports_saved += bool(future.result())
            print_centered(f"Processed {i + 1:2}/{total_funds}: {fund['Fund']}", "-")

    print_centered("All funds processed", "-")
    if reports_saved:
        _warn_on_unregistered_splits()
    return reports_saved


def _warn_on_unregistered_splits():
    """
    Warns when the freshly written quarter contains a split the registry does
    not know about, since those comparisons were computed on a stale registry.
    """
    quarter = get_last_quarter()
    if not quarter:
        return

    missing = unregistered_splits_for_quarter(quarter, load_split_factors())
    for split in missing:
        logger.warning(
            "Unregistered split on %s in %s (factor %s)",
            log_safe(str(split["CUSIP"])),
            log_safe(quarter),
            split["Factor"],
        )
    if missing:
        logger.warning("Run `pipenv run gen-splits` then `pipenv run regenerate` to correct them")


def process_fund_nq(fund, *, snapshot: SubmissionSnapshot | None = None):
    """
    Fetches and processes non-quarterly (13D/G, Form 4) filings for a single fund.

    This function identifies the date of the fund's latest 13F filing and then searches for any non-quarterly filings submitted after that date.
    It handles funds with multiple associated CIKs.

    Args:
        fund (dict): A dictionary containing the fund's information, including 'CIK', 'CIKs', 'Fund' name, and 'Denomination'.

    Returns:
        tuple: A tuple containing the fund's name and a list of pandas DataFrames, where each DataFrame represents the processed non-quarterly filings.
               The list is empty if no new filings are found, and None if any fetch failed.
    """
    fund_results: list[pd.DataFrame] = []
    snapshot = snapshot or SubmissionSnapshot()

    def _fetch_nq(cik_to_process, latest_date) -> pd.DataFrame | None | bool:
        """
        Returns the processed filings of one CIK, None when there are none, or False on failure.
        """
        filings = fetch_non_quarterly_after_date(cik_to_process, latest_date, snapshot=snapshot)
        if filings is None:
            return False
        if filings:
            filings_df = get_non_quarterly_filings_dataframe(
                filings, fund["Denomination"], cik_to_process
            )
            if filings_df is not None:
                filings_df = filings_df.copy()
                filings_df.insert(0, "Fund", fund["Fund"])
                return filings_df
        return None

    primary = fund["CIK"].strip()
    latest_13f_date = get_latest_13f_filing_date(primary, snapshot=snapshot)
    additional = (fund.get("CIKs") or "").split(",")
    for cik in dict.fromkeys((primary, *map(str.strip, additional))):
        if not cik:
            continue
        result = _fetch_nq(cik, latest_13f_date)
        if result is False:
            logger.warning(
                "Non-quarterly fetch failed for %s: keeping its existing filings.",
                log_safe(fund["Fund"]),
            )
            return (fund["Fund"], None)
        if isinstance(result, pd.DataFrame):
            fund_results.append(result)

    return (fund["Fund"], fund_results)


def _carried_over_nq_filings(existing: pd.DataFrame, failed_funds: list[str]) -> list[pd.DataFrame]:
    """
    Returns the saved non-quarterly rows of funds whose fetch failed, so a transient
    SEC failure does not erase them when the file is rewritten.
    """
    if not failed_funds or existing.empty:
        return []
    kept = existing[existing["Fund"].isin(failed_funds)].copy()
    for column in ("Date", "Filing_Date"):
        kept[column] = pd.to_datetime(kept[column], errors="coerce")
    return [kept] if not kept.empty else []


def _save_nq_with_carry_over(nq_filings: list[pd.DataFrame], failed_funds: list[str]) -> bool:
    """
    Rewrites non_quarterly.csv with this run's filings plus the failed funds' saved
    rows, reading and writing under one lock. Returns False when the file was left
    untouched because the existing rows could not be read or the write failed.
    """
    nq_path = non_quarterly_path()
    with file_lock(nq_path):
        if failed_funds:
            try:
                existing = read_non_quarterly_rows(nq_path)
            except Exception:
                logger.error(
                    "Could not read existing non-quarterly filings: file left untouched",
                    exc_info=True,
                )
                return False
            nq_filings = nq_filings + _carried_over_nq_filings(existing, failed_funds)
            NQ_FUNDS_CARRIED_OVER.inc(len(failed_funds))
        try:
            write_non_quarterly_filings(nq_filings, nq_path)
        except Exception:
            logger.error("Could not save non-quarterly filings to %s", nq_path, exc_info=True)
            return False
    return True


def run_fetch_nq_filings(*, snapshot: SubmissionSnapshot | None = None) -> NqFetchOutcome:
    """
    2. Fetches and saves the latest non-quarterly filings for all known hedge funds.

    This function orchestrates the fetching of recent 13D/G and Form 4 filings for all funds in the database.
    It uses a process pool for parallel execution and saves the consolidated results into a single database file.
    """
    hedge_funds = load_hedge_funds()
    total_funds = len(hedge_funds)
    print(f"Fetching Non Quarterly filings for all {total_funds} funds...")
    nq_filings = []
    failed_funds: list[str] = []
    completed_count = 0

    # I/O-bound: threads share the SEC connection pool and rate limiter, so a
    # single process with a thread pool is enough to stay within EDGAR's budget.
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {
            executor.submit(copy_context().run, process_fund_nq, fund, snapshot=snapshot): fund
            for fund in hedge_funds
        }

        for future in as_completed(futures):
            fund = futures[future]
            completed_count += 1
            try:
                fund_name, results = future.result()
            except Exception:
                fund_name, results = fund["Fund"], None
                logger.error(
                    "Non-quarterly processing failed for %s", log_safe(fund_name), exc_info=True
                )
            if results is None:
                failed_funds.append(fund_name)
            elif results:
                nq_filings.extend(results)
            print_centered(f"Processed {completed_count:2}/{total_funds}: {fund_name}", "-")

    failed = tuple(sorted(failed_funds))

    if not _save_nq_with_carry_over(nq_filings, failed_funds):
        print_centered("❌ Non-quarterly filings were not saved; the existing file is unchanged.")
        return NqFetchOutcome(total_funds, 0, failed, saved=False)
    rows_saved = sum(len(frame) for frame in nq_filings)
    print_centered(f"All funds processed - {rows_saved} new filing row(s) saved", "-")
    if failed_funds:
        logger.warning(
            "Kept existing non-quarterly filings for %d fund(s) whose fetch failed: %s",
            len(failed_funds),
            log_safe(", ".join(failed), max_len=500),
        )
    return NqFetchOutcome(total_funds, rows_saved, failed, saved=True)


def run_fund_report():
    """
    3. Generates a 13F comparison report for a single, user-selected fund and period.

    This function prompts the user to choose a hedge fund from the known list and select a historical period (offset).
    It then triggers the processing for that specific fund and period to generate and save a comparison report.
    """
    selected_fund = select_fund("Select the hedge fund for 13F report generation:")
    if not selected_fund:
        return

    selected_period = select_period()
    if selected_period is not None:
        process_fund(selected_fund, offset=selected_period[0])


def run_manual_cik_report():
    """
    4. Generates a 13F comparison report for a manually entered CIK.

    This function allows the user to input a 10-digit CIK directly and select a historical period (offset).
    It then triggers the processing for that CIK to generate and save a comparison report.
    """
    cik = input("Enter 10-digit CIK number: ").strip()
    if not cik:
        print("❌ CIK cannot be empty.")
        return

    selected_period = select_period()
    if selected_period is not None:
        process_fund({"CIK": cik}, offset=selected_period[0])


def run_ticker_update():
    """
    5. Updates a stock ticker across the entire database.

    This function prompts the user to enter an old ticker and a new ticker,
    then updates all occurrences in stocks.csv, all quarterly filings, and non-quarterly filings.
    """
    horizontal_rule()
    print_centered("TICKER UPDATE UTILITY")
    horizontal_rule()
    print("This will update a ticker across:")
    print("  - stocks.csv (master data file)")
    print("  - All filings")
    horizontal_rule()

    old_ticker = input("Enter the OLD ticker to replace: ").strip().upper()
    if not old_ticker:
        print("❌ Old ticker cannot be empty.")
        return

    new_ticker = input("Enter the NEW ticker: ").strip().upper()
    if not new_ticker:
        print("❌ New ticker cannot be empty.")
        return

    new_company = (
        input("Enter the NEW company name (leave empty to keep current): ").strip() or None
    )

    updated = update_ticker(old_ticker, new_ticker, new_company=new_company)
    if updated:
        logger.success("Updated %d stock row(s)", updated)


def run_cusip_ticker_update():
    """
    6. Updates a stock ticker for a single CUSIP across the entire database.

    This function prompts the user to enter a CUSIP and a new ticker,
    then updates that specific CUSIP in stocks.csv, all quarterly filings, and non-quarterly filings.
    """
    horizontal_rule()
    print_centered("CUSIP TICKER UPDATE UTILITY")
    horizontal_rule()
    print("This will update the ticker for a single CUSIP across:")
    print("  - stocks.csv (master data file)")
    print("  - All filings")
    horizontal_rule()

    cusip = input("Enter the CUSIP: ").strip()
    if not cusip:
        print("❌ CUSIP cannot be empty.")
        return

    new_ticker = input("Enter the NEW ticker: ").strip().upper()
    if not new_ticker:
        print("❌ New ticker cannot be empty.")
        return

    new_company = (
        input("Enter the NEW company name (leave empty to keep current): ").strip() or None
    )

    if update_ticker_for_cusip(cusip, new_ticker, new_company=new_company):
        logger.success("Updated ticker for CUSIP %s", log_safe(cusip))


def run_auto_ticker_update():
    """
    8. Automatically detects and applies recent ticker symbol changes from NASDAQ,
    then optionally reconciles the whole stocks.csv against OpenFIGI.

    The NASDAQ feed only covers its own recent window; the OpenFIGI pass finds
    older renames by mapping every tracked CUSIP to its current US symbol.
    """
    horizontal_rule()
    print_centered("AUTO TICKER UPDATE (NASDAQ)")
    horizontal_rule()
    _run_nasdaq_ticker_update()
    horizontal_rule()
    _run_figi_reconciliation()


def _run_nasdaq_ticker_update():
    """
    Detects and applies ticker changes from the NASDAQ symbol-change feed.
    """
    print("Fetching recent symbol changes from NASDAQ...")

    from app.stocks.ticker_changes import apply_ticker_change, detect_applicable_ticker_changes

    result = detect_applicable_ticker_changes()

    if not result["total_changes"]:
        print("❌ Could not fetch symbol changes from NASDAQ.")
        return

    applicable = result["applicable"]

    for skipped in result["skipped"]:
        print(
            f"  🚫 {skipped['oldSymbol']} → {skipped['newSymbol']} skipped — {skipped['reason']} "
            f"(NASDAQ: '{skipped['companyName']}', tracked: '{', '.join(skipped['trackedCompanies'])}')"
        )

    if not applicable:
        print(
            f"✅ No ticker changes apply to the {result['total_changes']} changes found. stocks.csv is up to date."
        )
        return

    print(f"Found {len(applicable)} applicable change(s):")
    for change in applicable:
        for cusip in change["cusips"]:
            print(
                f"  🔄 {change['oldSymbol']} → {change['newSymbol']} (CUSIP {cusip}) — {change['companyName']}"
            )

    horizontal_rule()
    confirm = input("Apply these changes? (y/N): ").strip().lower()
    if confirm != "y":
        print("Cancelled.")
        return

    applied = sum(apply_ticker_change(change) is not None for change in applicable)
    print_centered(f"{applied} of {len(applicable)} ticker change(s) applied", "-")


def _run_figi_reconciliation():
    """
    Optionally reconciles every stocks.csv CUSIP against OpenFIGI's current US
    symbol and applies the confirmed stale-ticker renames.
    """
    from app.stocks.libraries.openfigi import OpenFIGI

    prompt = "Run full OpenFIGI reconciliation of stocks.csv? (y/N): "
    if input(prompt).strip().lower() != "y":
        return

    if not OpenFIGI.API_KEY:
        print("🚨 No OPENFIGI_API_KEY set: this will take ~1 hour at unauthenticated rate limits.")
        if input("Continue anyway? (y/N): ").strip().lower() != "y":
            return

    from app.stocks.ticker_changes import detect_stale_tickers

    print("Reconciling all CUSIPs against OpenFIGI (about a minute with an API key)...")
    result = detect_stale_tickers()
    print(
        f"Checked {result['checked']} rows ({result['resolved']} resolved by OpenFIGI): "
        f"{len(result['candidates'])} stale ticker(s) found."
    )

    if not result["candidates"]:
        return

    for c in result["candidates"]:
        print(f"  🔄 {c['oldTicker']} → {c['newTicker']} (CUSIP {c['cusip']}) — {c['company']}")

    horizontal_rule()
    choice = input("Apply changes? (a = all / c = choose per change / N = none): ").strip().lower()
    if choice not in ("a", "c"):
        print("Cancelled.")
        return

    to_apply = result["candidates"]
    if choice == "c":
        to_apply = [
            c
            for c in to_apply
            if input(f"Apply {c['oldTicker']} → {c['newTicker']} ({c['company']})? (y/N): ")
            .strip()
            .lower()
            == "y"
        ]

    if not to_apply:
        print("Nothing selected.")
        return

    updated = sum(update_ticker_for_cusip(c["cusip"], c["newTicker"]) > 0 for c in to_apply)
    print_centered(f"{updated} of {len(to_apply)} stale ticker(s) updated", "-")


def run_delete_fund():
    """
    8. Deletes a hedge fund from the database and adds it to the excluded list.
    """
    selected_fund = select_fund("Select the hedge fund to DELETE:")
    if not selected_fund:
        return

    fund_name = selected_fund["Fund"]
    fund_url = selected_fund.get("URL", "")
    if fund_url:
        print(f"Fund URL on record: {fund_url}")
    else:
        print("⚠️  No URL on record for this fund.")

    print(f"To confirm deletion of '{fund_name}', please retype its name.")
    typed = input("Fund name: ").strip()

    if typed == fund_name:
        delete_fund_from_database(selected_fund)
    else:
        print("❌ Name mismatch. Deletion aborted.")


def run_restore_fund():
    """
    9. Restores a hedge fund from the excluded list back to the active database.
    """
    selected_fund = select_excluded_fund("Select the excluded hedge fund to RESTORE:")
    if not selected_fund:
        return

    fund_name = selected_fund["Fund"]
    print(f"Restoring '{fund_name}' will move it back to the active hedge funds list.")
    confirm = input("Proceed? (y/N): ").strip().lower()

    if confirm == "y":
        restore_fund_to_database(selected_fund)
    else:
        print("❌ Restoration aborted.")


def print_missing_quarters_report():
    """
    10. Shows funds with missing quarters.
    """
    horizontal_rule()
    print_centered("MISSING QUARTERS REPORT")
    horizontal_rule()

    missing_quarters = get_funds_missing_quarters()

    if not missing_quarters:
        print("✅ No funds with missing quarters found.")
        return

    data = [[fund, ", ".join(quarters)] for fund, quarters in missing_quarters.items()]

    print_centered_table(
        tabulate(data, headers=["Fund", "Missing Quarters"], tablefmt="psql", stralign="left")
    )
    horizontal_rule()


def run_rebuild_strategy_performance():
    """
    11. Rebuilds the strategy-performance backtest (Avg Portfolio vs SPY) CSV.
    """
    print_centered("Rebuilding strategy performance (Avg Portfolio) vs SPY...")
    path = rebuild_strategy_performance()
    print(f"✅ Strategy performance written to {path}")


if __name__ == "__main__":
    actions = {
        "0": exit_app,
        "1": run_all_funds_report,
        "2": run_fetch_nq_filings,
        "3": run_fund_report,
        "4": run_manual_cik_report,
        "5": run_ticker_update,
        "6": run_cusip_ticker_update,
        "7": run_auto_ticker_update,
        "8": run_delete_fund,
        "9": run_restore_fund,
        "10": print_missing_quarters_report,
        "11": run_rebuild_strategy_performance,
    }

    while True:
        try:
            horizontal_rule()
            print_centered(APP_NAME)
            horizontal_rule()
            print("0. Exit")
            print("1. Generate latest 13F reports for all known hedge funds")
            print("2. Fetch latest non-quarterly filings for all known hedge funds")
            print("3. Generate 13F report for a known hedge fund")
            print("4. Manually enter a hedge fund CIK to generate a 13F report")
            print("5. Update a stock ticker across the entire database")
            print("6. Update a stock ticker for a single CUSIP")
            print("7. Auto-detect and apply ticker changes (NASDAQ)")
            print("8. Delete a hedge fund from the database")
            print("9. Restore an excluded hedge fund to the database")
            print("10. Show funds with missing quarters")
            print("11. Rebuild strategy performance (Avg Portfolio backtest)")
            horizontal_rule()

            choice = input("Choose an option (0-11): ")
            action = actions.get(choice)
            if action:
                if action() is False:
                    break
            else:
                print("❌ Invalid selection. Try again.")
        except KeyboardInterrupt:
            print("\nOperation cancelled by user. Bye! 👋")
            break
