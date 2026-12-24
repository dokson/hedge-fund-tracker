import pandas as pd

from app.analysis.depositary import listed_units
from app.database import (
    filings_by_quarter,
    get_last_quarter_for_fund,
    load_non_quarterly_data,
    nq_position_key,
)
from app.scraper.xml_processor import xml_to_dataframe_4, xml_to_dataframe_schedule
from app.stocks.libraries.yfinance import YFinance
from app.stocks.price_fetcher import PriceFetcher
from app.stocks.ticker_resolver import TickerResolver
from app.utils.github import open_issue
from app.utils.logger import get_logger, log_safe
from app.utils.pd import coalesce, format_value_series, get_numeric_series
from app.utils.strings import format_percentage, get_quarter_date

logger = get_logger(__name__)


def _normalize_to_listed_units(filings: pd.DataFrame) -> pd.DataFrame:
    """
    Restates share counts into the units of the security listed in the US, so a
    foreign issuer's ordinary shares are not priced or merged as receipts.

    A US issuer has no receipts: unless its filing states a ratio, a mismatch
    with the shares outstanding is only the provider lagging a share issue.
    """
    if "Class_Pct" not in filings.columns:
        return filings

    outstanding: dict[str, int | None] = {}
    for index, row in filings.iterrows():
        ticker = row["Ticker"]
        if not ticker or pd.isna(ticker) or pd.isna(row["Class_Pct"]):
            continue
        if row["US_Issuer"] and pd.isna(row["ADS_Ratio"]):
            continue

        if ticker not in outstanding:
            outstanding[ticker] = YFinance.get_shares_outstanding(ticker)

        units = listed_units(row["Shares"], row["Class_Pct"], outstanding[ticker], row["ADS_Ratio"])
        if units is None:
            continue

        filings.at[index, "Shares"] = units
        logger.info(
            "%s: restating %s reported shares as %s listed units",
            log_safe(str(ticker)),
            row["Shares"],
            units,
        )

    return filings


def get_non_quarterly_filings_dataframe(
    non_quarterly_filings: list[dict], fund_denomination: str, cik: str
) -> pd.DataFrame | None:
    """
    Processes all raw schedule filings (13D/G + 4) and returns a DataFrame with the most recent holding for each CUSIP.

    - Iterates through a list of filings, converting XML content to a DataFrame.
    - Filters the data to find holdings associated with the fund, trying by denomination first, then by CIK.
    - Combines all valid filings and de-duplicates them to keep only the latest entry per CUSIP.
    """
    filing_list = []

    for filing in non_quarterly_filings:
        if filing["type"] == "SCHEDULE":
            filing_df = xml_to_dataframe_schedule(filing["xml_content"])
        else:
            filing_df = xml_to_dataframe_4(filing["xml_content"])

        filing_df = filing_df[filing_df["CIK"] != cik]
        if filing_df.empty:
            logger.info(
                "%s filing (%s) is referring to %s (%s) shares itself: skipping because it is not relevant.",
                filing["type"],
                filing["date"],
                log_safe(fund_denomination),
                log_safe(cik),
            )
            continue

        filtered_df = filing_df[filing_df["Owner"].str.upper() == fund_denomination.upper()].copy()
        if filtered_df.empty:
            filtered_df = filing_df[filing_df["Owner_CIK"] == cik].copy()

        if not filtered_df.empty:
            if filing["type"] == "4":
                filtered_df = TickerResolver.assign_cusip(filtered_df)
            filtered_df["Filing_Date"] = pd.to_datetime(filing["date"])
            filtered_df["Accepted_On"] = pd.to_datetime(filing["accepted_on"])
            filing_list.append(filtered_df)
        else:
            # If no match is found, open an issue on GitHub to investigate `hedge_funds.csv` file
            subject = f"Hedge Fund Tracker Alert: CIK/Denomination not found in filing on {filing['date']}."
            body = (
                f"CIK:'{cik}' / Denomination '{fund_denomination}'\n"
                f"Filing Type: {filing['type']}\n"
                f"Filing Date: {filing['date']}\n\n"
                f"Filing Content:\n{filing_df.to_string()}"
            )
            open_issue(subject, body)

    if not filing_list:
        return None

    non_quarterly_filings_df = pd.concat(filing_list, ignore_index=True)
    non_quarterly_filings_df = TickerResolver.resolve_ticker(non_quarterly_filings_df)

    # Keep only the most recent accepted entry per position and Date: amendments can share a Filing Date
    non_quarterly_filings_df = non_quarterly_filings_df.assign(
        _Key=nq_position_key(non_quarterly_filings_df)
    )
    non_quarterly_filings_df = (
        non_quarterly_filings_df.sort_values(by=["_Key", "Date", "Accepted_On"], ascending=False)
        .drop_duplicates(subset=["_Key", "Date"], keep="first")
        .drop(columns="_Key")
    )

    non_quarterly_filings_df = _normalize_to_listed_units(non_quarterly_filings_df)

    # Initialize columns before the loop to prevent KeyError
    non_quarterly_filings_df["Value"] = pd.NA
    non_quarterly_filings_df["Avg_Price"] = pd.NA

    for index, row in non_quarterly_filings_df.iterrows():
        ticker = row["Ticker"]
        if ticker is None or pd.isna(ticker):
            if row["Shares"] == 0:
                non_quarterly_filings_df.at[index, "Value"] = 0
            continue
        date = row["Date"].date()
        price = PriceFetcher.get_avg_price(ticker, date)
        if price:
            non_quarterly_filings_df.at[index, "Avg_Price"] = price
            non_quarterly_filings_df.at[index, "Value"] = price * row["Shares"]
        else:
            # If shares are 0, value is 0 regardless of price availability
            if row["Shares"] == 0:
                non_quarterly_filings_df.at[index, "Value"] = 0
            logger.warning("Could not find price for %s on %s.", log_safe(ticker), date)

    # Numerics to String format
    non_quarterly_filings_df["Value"] = format_value_series(non_quarterly_filings_df["Value"])
    non_quarterly_filings_df["Avg_Price"] = format_value_series(
        non_quarterly_filings_df["Avg_Price"]
    )

    return non_quarterly_filings_df[
        ["CUSIP", "Ticker", "Company", "Shares", "Value", "Avg_Price", "Date", "Filing_Date"]
    ]


def drop_superseded_filings(
    filings: pd.DataFrame, quarters: dict[str, set[str]] | None = None
) -> pd.DataFrame:
    """
    Keeps the filings dated after the quarter end of their fund's latest 13F.

    A 13D/G or Form 4 dated on or before that day is older than the 13F (a
    13G can be filed months after its event date) and would replace a newer
    share count with a stale one; a fund with no 13F on file keeps them all.
    """
    if filings.empty:
        return filings
    if quarters is None:
        quarters = filings_by_quarter()
    cutoffs = {
        fund: pd.Timestamp(get_quarter_date(quarter))
        for fund in filings["Fund"].unique()
        if (quarter := get_last_quarter_for_fund(fund, quarters))
    }
    cutoff = pd.to_datetime(filings["Fund"].map(cutoffs))
    return filings[~(pd.to_datetime(filings["Date"]) <= cutoff)]


def update_quarter_with_nq_filings(
    quarter_df: pd.DataFrame,
    funds_to_update: list[str],
    idx_13f_funds: list[str] | None = None,
    *,
    filings: dict[str, set[str]] | None = None,
    schedule: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Updates the 13F holdings dataframe with more recent data from non quarterly filings.

    - For existing CUSIPs, it updates 'Shares' and recalculates 'Value' based on the original price.
    - For new CUSIPs, it adds the row with 'Value' as N/A.

    Args:
        quarter_df (pd.DataFrame): The DataFrame with 13F data for a given quarter.
        funds_to_update (list[str]): The list of fund whose data should be updated with non quarterly filings.
        idx_13f_funds (list[str], optional): The list of funds that have officially filed a 13F for this quarter.
    """
    if schedule is None:
        schedule = load_non_quarterly_data()
    schedule_df = drop_superseded_filings(schedule, filings)
    schedule_df = schedule_df[schedule_df["Fund"].isin(funds_to_update)].set_index(
        ["Fund", "CUSIP"]
    )
    schedule_df["Value_Num"] = get_numeric_series(schedule_df["Value"])

    updated_df = pd.merge(
        quarter_df,
        schedule_df,
        on=["Fund", "CUSIP"],
        how="outer",
        suffixes=("_13f", "_schedule"),
        indicator=True,
    )

    # Read before the merge moves the share counts: a fund's first 13F lists what it already
    # held, while one that has yet to file this quarter shows its history in its last report.
    held_before = updated_df["Shares_13f"] > updated_df["Delta_Shares"]
    if idx_13f_funds is not None:
        late = ~updated_df["Fund"].isin(idx_13f_funds)
        held_before |= late & (updated_df["Shares_13f"] > 0)
    updated_df["Has_History"] = held_before.groupby(updated_df["Fund"]).transform("any")

    updated_df["Ticker"] = coalesce(updated_df["Ticker_13f"], updated_df["Ticker_schedule"])
    updated_df["Company"] = coalesce(
        updated_df["Company_13f"], updated_df["Company_schedule"].str.upper()
    )
    updated_df["Shares"] = coalesce(updated_df["Shares_schedule"], updated_df["Shares_13f"]).astype(
        "int64"
    )
    updated_df["Delta_Shares"] = coalesce(
        updated_df["Shares_schedule"] - coalesce(updated_df["Shares_13f"], 0),
        updated_df["Delta_Shares"],
    ).astype("int64")
    # Value delta on a single price basis: subtracting the quarter-end 13F
    # value from the filing-date NQ value would count pure price drift as
    # traded value and could flip the buyer/seller signal.
    nq_price = coalesce(
        (updated_df["Value_Num_schedule"] / updated_df["Shares_schedule"]).where(
            updated_df["Shares_schedule"] > 0
        ),
        (updated_df["Value_Num_13f"] / updated_df["Shares_13f"]).where(
            updated_df["Shares_13f"] > 0
        ),
    )
    nq_delta_shares = updated_df["Shares_schedule"] - coalesce(updated_df["Shares_13f"], 0)
    updated_df["Delta_Value_Num"] = coalesce(
        nq_delta_shares * nq_price,
        updated_df["Delta_Value_Num"],
    )

    updated_df["Delta"] = [
        "NEW"
        if pd.isna(held) or held == 0
        else "CLOSE"
        if reported == 0
        else (reported - held) / held * 100
        if not pd.isna(reported)
        else format_percentage(delta)
        for held, reported, delta in zip(
            updated_df["Shares_13f"],
            updated_df["Shares_schedule"],
            updated_df["Delta"],
            strict=True,
        )
    ]

    updated_df["Value_Num"] = coalesce(
        updated_df["Value_Num_schedule"], updated_df["Value_Num_13f"]
    )
    total_value_per_fund = updated_df.groupby("Fund")["Value_Num"].transform("sum")
    updated_df["Portfolio_Pct"] = (updated_df["Value_Num"] / total_value_per_fund) * 100

    # A fund yet to file this quarter keeps only the positions with activity in it, weighted
    # on its whole book: alone, one Form 4 would read as 100% of the fund.
    if idx_13f_funds is not None:
        updated_df = updated_df[
            updated_df["Fund"].isin(idx_13f_funds) | (updated_df["_merge"] != "left_only")
        ]

    return updated_df[
        [
            "Fund",
            "CUSIP",
            "Ticker",
            "Company",
            "Shares",
            "Delta_Shares",
            "Value_Num",
            "Delta_Value_Num",
            "Delta",
            "Portfolio_Pct",
            "Has_History",
        ]
    ]
