import numpy as np
import pandas as pd

from app.analysis.non_quarterly import update_quarter_with_nq_filings
from app.database import (
    filings_by_quarter,
    get_last_quarter_for_fund,
    last_usable_quarter,
    load_fund_data,
    load_non_quarterly_data,
    load_quarterly_data,
    load_stocks,
)
from app.stocks.utils.identifiers import is_equity_cusip
from app.utils.pd import get_numeric_series, get_percentage_number_series
from app.utils.strings import format_percentage

# The part of a fund's position held in the company's own shares, and where it comes from.
STOCK_COLUMNS = {
    "Stock_Shares": "Shares",
    "Stock_Delta_Value": "Delta_Value_Num",
    "Stock_Pct": "Portfolio_Pct",
}


def aggregate_quarter_by_fund(df_quarter: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregates quarter fund holdings at the Ticker level.

    Args:
        df_quarter (pd.DataFrame): The DataFrame containing quarterly data.

    Returns:
        pd.DataFrame: An aggregated DataFrame.
    """
    stocks = load_stocks()
    if not df_quarter.empty:
        # A company's multiple CUSIPs must aggregate under the same master ticker and name.
        df_quarter = df_quarter.merge(
            stocks[["Ticker", "Company"]],
            how="left",
            left_on="CUSIP",
            right_index=True,
            suffixes=("_filed", ""),
        )
        # Form 4 supplies the ticker even when reverse CUSIP lookup fails.
        missing = df_quarter["CUSIP"].isna() | df_quarter["CUSIP"].eq("")
        if missing.any():
            for column in ("Ticker", "Company"):
                df_quarter.loc[missing, column] = df_quarter.loc[missing, f"{column}_filed"]

    positions = df_quarter.groupby(["Fund", "Ticker", "Company"])
    df_fund_quarter = positions.agg(
        Shares=("Shares", "sum"),
        Delta_Shares=("Delta_Shares", "sum"),
        Value=("Value_Num", "sum"),
        Delta_Value=("Delta_Value_Num", "sum"),
        Portfolio_Pct=("Portfolio_Pct", "sum"),
    )
    # The Smart Score rates companies: a convertible bond is not a holder of the stock, and an
    # ETF is not a stock pick. Both leave these columns blank.
    cusips = df_quarter["CUSIP"].fillna("").astype(str)
    etfs = stocks.loc[stocks["Industry"] == "ETF", "Ticker"]
    is_stock = (cusips.eq("") | cusips.map(is_equity_cusip)) & ~df_quarter["Ticker"].isin(etfs)
    keys = [df_quarter[column] for column in ("Fund", "Ticker", "Company")]
    for column, source in STOCK_COLUMNS.items():
        shares = df_quarter[source].where(is_stock)
        df_fund_quarter[column] = shares.groupby(keys).sum(min_count=1)
    if "Has_History" in df_quarter:
        df_fund_quarter["Has_History"] = positions["Has_History"].any()
    df_fund_quarter = df_fund_quarter.reset_index()

    # If the sum of Portfolio_Pct is 0 but there are shares, it means the position is composed of <0.01% holdings
    # We assign a small non-zero value to represent this
    df_fund_quarter.loc[
        (df_fund_quarter["Portfolio_Pct"] == 0) & (df_fund_quarter["Shares"] > 0), "Portfolio_Pct"
    ] = 0.009
    df_fund_quarter.loc[
        (df_fund_quarter["Stock_Pct"] == 0) & (df_fund_quarter["Stock_Shares"] > 0), "Stock_Pct"
    ] = 0.009

    # 1. Calculate Portfolio_Pct_Rank for each stock within each fund
    df_fund_quarter["Portfolio_Pct_Rank"] = df_fund_quarter.groupby("Fund")["Portfolio_Pct"].rank(
        ascending=False, method="min"
    )

    # 2. Calculate Fund_Concentration_Ratio (Sum of Portfolio_Pct for top 10 holdings) for each fund
    concentration_map = (
        df_fund_quarter[df_fund_quarter["Portfolio_Pct_Rank"] <= 10]
        .groupby("Fund")["Portfolio_Pct"]
        .sum()
        .to_dict()
    )
    df_fund_quarter["Fund_Concentration_Ratio"] = df_fund_quarter["Fund"].map(concentration_map)

    # 3. Calculate Shares_Delta_Pct (Velocity of accumulation)
    # We only care about existing positions to avoid inflating new entry numbers
    previous_shares = df_fund_quarter["Shares"] - df_fund_quarter["Delta_Shares"]
    df_fund_quarter["Shares_Delta_Pct"] = np.where(
        (previous_shares > 0) & (df_fund_quarter["Shares"] > 0),
        (df_fund_quarter["Delta_Shares"] / previous_shares) * 100,
        0,
    )

    # Calculate 'Delta' based on aggregated values (for display/legacy compatibility)
    df_fund_quarter["Delta"] = [
        "CLOSE"
        if shares == 0
        else "NO CHANGE"
        if delta == 0
        else "NEW"
        if shares > 0 and shares == delta
        else format_percentage(delta / (shares - delta) * 100, True)
        for shares, delta in zip(
            df_fund_quarter["Shares"], df_fund_quarter["Delta_Shares"], strict=True
        )
    ]

    return df_fund_quarter


def prepare_numeric_holdings(df: pd.DataFrame) -> None:
    """
    Add numeric value, change and portfolio weight columns to the holdings in place.
    """
    df["Delta_Value_Num"] = get_numeric_series(df["Delta_Value"])
    df["Value_Num"] = get_numeric_series(df["Value"])
    df["Portfolio_Pct"] = get_percentage_number_series(df["Portfolio%"])


def get_quarter_data(quarter: str | None = None, *, fund: str | None = None) -> pd.DataFrame:
    """
    Loads and prepares quarterly data for analysis.

    - Loads raw quarterly data from CSV files.
    - If the specified quarter is the most recent one, it integrates the latest non-quarterly filings (13D/G, Form 4).
    - If a fund has not yet filed for the current quarter but has non-quarterly data, it pulls its most recent previous 13F as a baseline.

    Args:
        quarter (str, optional): The quarter to load, in 'YYYYQN' format. Defaults
            to the last available quarter, resolved at call time (not import time,
            so a long-running process picks up newly added quarters).
        fund: Restrict the analysis to one fund's filing and subsequent activity.

    Returns:
        pd.DataFrame: A DataFrame containing the prepared quarterly data.
    """
    filings = filings_by_quarter()
    latest = last_usable_quarter({q: len(names) for q, names in filings.items()})
    if quarter is None:
        if latest is None:
            raise IndexError("No quarter folders in the database")
        quarter = latest

    df_quarter = load_fund_data(fund, quarter) if fund is not None else load_quarterly_data(quarter)

    idx_13f_funds = df_quarter["Fund"].unique().tolist()
    funds_to_update = [
        name for name in idx_13f_funds if get_last_quarter_for_fund(name, filings) == quarter
    ]
    # The merge recomputes weights for the whole quarter, even on funds without a schedule.
    merge_quarter = bool(funds_to_update) or (
        fund is not None
        and any(
            get_last_quarter_for_fund(name, filings) == quarter for name in filings.get(quarter, ())
        )
    )
    schedule = None
    if quarter == latest or merge_quarter:
        schedule = load_non_quarterly_data()
        if fund is not None and not schedule.empty:
            schedule = schedule[schedule["Fund"] == fund]
    if quarter == latest and schedule is not None and not schedule.empty:
        for name in schedule["Fund"].unique():
            if name in funds_to_update:
                continue
            baseline = get_last_quarter_for_fund(name, filings)
            if baseline and baseline != quarter:
                previous = load_fund_data(name, baseline)
                if not previous.empty:
                    df_quarter = pd.concat([df_quarter, previous], ignore_index=True)
            funds_to_update.append(name)

    prepare_numeric_holdings(df_quarter)

    if merge_quarter or funds_to_update:
        df_quarter = update_quarter_with_nq_filings(
            df_quarter, funds_to_update, idx_13f_funds, filings=filings, schedule=schedule
        )

    return df_quarter


def _calculate_fund_level_flags(df_fund_quarter: pd.DataFrame) -> pd.DataFrame:
    """
    Adds boolean flags to the fund-level DataFrame to categorize fund activity for each stock.

    Funds with no position left are dropped first: a fund that closed everything (or handed its
    mandates to another manager) has left the universe, it is not a seller of what it held.

    Args:
        df_fund_quarter (pd.DataFrame): DataFrame with fund-level holdings data.

    Returns:
        pd.DataFrame: The active funds' rows with added boolean columns for activity type (e.g., 'is_buyer', 'is_seller', 'is_new').
    """
    df = df_fund_quarter[df_fund_quarter.groupby("Fund")["Shares"].transform("max") > 0].copy()
    df["is_buyer"] = df["Delta_Value"] > 0
    df["is_seller"] = df["Delta_Value"] < 0
    df["is_holder"] = df["Shares"] > 0
    df["is_new"] = (df["Shares"] > 0) & (df["Shares"] == df["Delta_Shares"])
    df["is_closed"] = df["Shares"] == 0

    # High Conviction Signal: NEW position in Top 10 OR > 3% weighting
    df["is_high_conviction"] = df["is_new"] & (
        (df["Portfolio_Pct_Rank"] <= 10) | (df["Portfolio_Pct"] > 3.0)
    )

    # A first filing discloses positions, it does not date their purchase.
    if "Has_History" in df:
        has_history = df["Has_History"]
    else:
        held_before = (df["Shares"] - df["Delta_Shares"]).clip(lower=0)
        has_history = held_before.groupby(df["Fund"]).transform("sum") > 0
    df["is_stock_holder"] = df["Stock_Shares"] > 0
    df["is_stock_buyer"] = (df["Stock_Delta_Value"] > 0) & has_history
    df["is_stock_seller"] = df["Stock_Delta_Value"] < 0

    return df


def _aggregate_stock_data(df_fund_quarter_with_flags: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregates fund-level data to the stock level.

    This function groups the data by stock and calculates summary statistics, such as total value, total delta value, and counts of different fund activities.

    Args:
        df_fund_quarter_with_flags (pd.DataFrame): DataFrame with fund-level data and activity flags.

    Returns:
        pd.DataFrame: An aggregated DataFrame with one row per stock, summarizing institutional activity.
    """
    aggregation_rules = {
        "Total_Value": ("Value", "sum"),
        "Total_Delta_Value": ("Delta_Value", "sum"),
        "Max_Portfolio_Pct": ("Portfolio_Pct", "max"),
        "Avg_Portfolio_Pct": ("Portfolio_Pct", "mean"),
        "Buyer_Count": ("is_buyer", "sum"),
        "Seller_Count": ("is_seller", "sum"),
        "Holder_Count": ("is_holder", "sum"),
        "New_Holder_Count": ("is_new", "sum"),
        "Close_Count": ("is_closed", "sum"),
        "High_Conviction_Count": ("is_high_conviction", "sum"),
        "Avg_Fund_Concentration": ("Fund_Concentration_Ratio", "mean"),
        "Stock_Holder_Count": ("is_stock_holder", "sum"),
        "Stock_Buyer_Count": ("is_stock_buyer", "sum"),
        "Stock_Seller_Count": ("is_stock_seller", "sum"),
    }

    by_stock = df_fund_quarter_with_flags.groupby(["Ticker", "Company"])
    df_agg = by_stock.agg(**aggregation_rules)
    # Blank when no fund reports the company's own shares.
    df_agg["Stock_Weight"] = by_stock["Stock_Pct"].sum(min_count=1)
    df_agg = df_agg.reset_index()

    # Calculate Avg_Ownership_Delta only for funds that increased their position (is_buyer)
    # but excluding NEW positions (to get a clean velocity of accumulation for existing holders)
    mask_accumulation = (
        df_fund_quarter_with_flags["is_buyer"] & ~df_fund_quarter_with_flags["is_new"]
    )
    avg_delta_map = (
        df_fund_quarter_with_flags[mask_accumulation]
        .groupby(["Ticker"])["Shares_Delta_Pct"]
        .mean()
        .to_dict()
    )
    df_agg["Ownership_Delta_Avg"] = df_agg["Ticker"].map(avg_delta_map).fillna(0)

    return df_agg


def _calculate_derived_metrics(df_analysis: pd.DataFrame) -> pd.DataFrame:
    """
    Calculates derived metrics like Net_Buyers, Delta, and modern institutional KPIs.
    """
    df = df_analysis.copy()
    df["Net_Buyers"] = df["Buyer_Count"] - df["Seller_Count"]
    df["Buyer_Seller_Ratio"] = np.where(
        df["Seller_Count"] > 0, df["Buyer_Count"] / df["Seller_Count"], np.inf
    )

    previous_total_value = np.where(
        df["Total_Value"] - df["Total_Delta_Value"] == 0,
        np.nan,
        df["Total_Value"] - df["Total_Delta_Value"],
    )
    df["Delta"] = np.where(
        (df_analysis["New_Holder_Count"] == df_analysis["Holder_Count"])
        & (df_analysis["Close_Count"] == 0),
        np.inf,
        df_analysis["Total_Delta_Value"] / previous_total_value * 100,
    )

    # KPIs for AI Prompt Analysis
    df["Portfolio_Concentration_Avg"] = df["Avg_Fund_Concentration"]

    return df


def aggregate_stock_level(fund_rows: pd.DataFrame) -> pd.DataFrame:
    """
    Compute stock consensus from ranked per-fund holdings.
    """
    flagged = _calculate_fund_level_flags(fund_rows)
    return _calculate_derived_metrics(_aggregate_stock_data(flagged))


def quarter_analysis(quarter: str) -> pd.DataFrame:
    """
    Analyze quarterly holdings including applicable 13D/G and Form 4 activity.
    """
    return aggregate_stock_level(aggregate_quarter_by_fund(get_quarter_data(quarter)))


def stock_analysis(ticker: str, quarter: str) -> pd.DataFrame:
    """
    Analyzes a single stock for a given quarter, returning a list of funds that hold it.

    Args:
        ticker (str): The stock ticker to analyze.
        quarter (str): The quarter in 'YYYYQN' format.

    Returns:
        pd.DataFrame: A DataFrame with fund-level details for the specified stock.
    """
    df_quarter = get_quarter_data(quarter)

    # Aggregates data for Ticker that may have multiple CUSIPs in the same hedge fund report
    return aggregate_quarter_by_fund(df_quarter[df_quarter["Ticker"] == ticker])


def fund_analysis(fund: str, quarter: str) -> pd.DataFrame:
    """
    Analyzes a single fund for a given quarter, returning its holdings.

    Args:
        fund (str): The fund to analyze.
        quarter (str): The quarter in 'YYYYQN' format.

    Returns:
        pd.DataFrame: A DataFrame with stock-level details for the specified fund.
    """
    return aggregate_quarter_by_fund(get_quarter_data(quarter, fund=fund))
