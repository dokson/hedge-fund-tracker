import pandas as pd

from app.analysis.filing_anomalies import delta_label, format_portfolio_weight
from app.stocks.ticker_resolver import TickerResolver
from app.stocks.utils.identifiers import is_equity_cusip
from app.utils.logger import get_logger, log_safe
from app.utils.pd import coalesce, format_value_series
from app.utils.strings import format_percentage, format_value

logger = get_logger(__name__)

# A price per share inside this range is an ordinary quarter, so the share basis did not change.
# Wider on the way down: reverse splits change the CUSIP, forward splits do not.
SAME_BASIS_PRICE_RATIO = (0.6, 1.4)


def _is_same_share_basis(position: pd.Series) -> bool:
    """
    True when the share counts of a position filed under two CUSIPs can be compared: they are
    equal, or the price per share moved no more than in an ordinary quarter.
    """
    if position["Shares"] == position["Shares_previous"]:
        return True
    price = position["Value"] / position["Shares"]
    price_previous = position["Value_previous"] / position["Shares_previous"]
    low, high = SAME_BASIS_PRICE_RATIO
    return low < price / price_previous < high


def _link_cusip_changes(
    df_comparison: pd.DataFrame, split_factors: dict[str, float]
) -> pd.DataFrame:
    """
    Collapses NEW/CLOSE row pairs resolving to the same ticker into a single
    continuing position, so a CUSIP change between quarters (reorganization,
    reverse split, merger) is not reported as a closed position plus a new one.
    Only unambiguous 1:1 pairs of equity-style CUSIPs are linked (a debt CUSIP
    resolving to the issuer's ticker is a different instrument, not a CUSIP
    change); linked rows keep the recent CUSIP. A split registered under either
    CUSIP restates the previous shares; without one, a row whose two share
    counts are not on the same basis is flagged via 'Basis_Changed'.
    """
    df_comparison["Basis_Changed"] = False

    equity_mask = df_comparison["CUSIP"].map(is_equity_cusip)
    new_mask = (
        equity_mask
        & (df_comparison["Shares_previous"] == 0)
        & (df_comparison["Shares"] > 0)
        & (df_comparison["Value"] > 0)
    )
    close_mask = (
        equity_mask
        & (df_comparison["Shares"] == 0)
        & (df_comparison["Shares_previous"] > 0)
        & (df_comparison["Value_previous"] > 0)
    )

    candidate_tickers = df_comparison.loc[new_mask | close_mask, "Ticker"].dropna().unique()
    rows_to_drop = []
    for ticker in candidate_tickers:
        if not ticker:
            continue
        new_rows = df_comparison.index[new_mask & (df_comparison["Ticker"] == ticker)]
        close_rows = df_comparison.index[close_mask & (df_comparison["Ticker"] == ticker)]
        if len(new_rows) != 1 or len(close_rows) != 1:
            continue
        new_row, close_row = new_rows[0], close_rows[0]
        carried = ["Shares_previous", "Value_previous"]
        df_comparison.loc[new_row, carried] = df_comparison.loc[close_row, carried].to_numpy()
        # The closed row already carries a factor registered under its own CUSIP.
        if df_comparison.at[close_row, "CUSIP"] not in split_factors:
            factor = split_factors.get(str(df_comparison.at[new_row, "CUSIP"]))
            if factor is None:
                df_comparison.at[new_row, "Basis_Changed"] = not _is_same_share_basis(
                    df_comparison.loc[new_row]
                )
            else:
                restated = df_comparison.loc[[new_row], "Shares_previous"] * factor
                df_comparison.loc[[new_row], "Shares_previous"] = restated.round().astype("int64")
        rows_to_drop.append(close_row)
        logger.info(
            "Linked CUSIP change for %s: %s → %s",
            log_safe(str(ticker)),
            log_safe(str(df_comparison.at[close_row, "CUSIP"])),
            log_safe(str(df_comparison.at[new_row, "CUSIP"])),
            emoji="🔗",
        )

    return df_comparison.drop(index=rows_to_drop)


def generate_comparison(
    df_recent: pd.DataFrame,
    df_previous: pd.DataFrame | None,
    split_factors: dict[str, float] | None = None,
) -> pd.DataFrame:
    """
    Generates a comparison report between the two DataFrames, calculating percentage change and indicating new positions.

    ``split_factors`` maps CUSIP to the split factor applied to the security
    between the two quarters (see app.analysis.splits). Share counts are filed
    as of quarter end, so the previous quarter's are restated onto the recent
    share basis before any delta is taken; otherwise a split reads as a
    purchase of several times the position's own size.
    """
    if df_recent.empty and (df_previous is None or df_previous.empty):
        return _total_row(0, 0, 0)
    if df_previous is None:
        df_previous = pd.DataFrame(columns=df_recent.columns)

    df_comparison = pd.merge(
        df_recent, df_previous, on=["CUSIP"], how="outer", suffixes=("_recent", "_previous")
    )

    for field in ("Shares", "Value"):
        for period in ("recent", "previous"):
            column = f"{field}_{period}"
            target = field if period == "recent" else column
            df_comparison[target] = (
                pd.to_numeric(df_comparison[column], errors="coerce").fillna(0).astype("int64")
            )

    if split_factors:
        factors = df_comparison["CUSIP"].map(split_factors).fillna(1.0).astype(float)
        df_comparison["Shares_previous"] = (
            (df_comparison["Shares_previous"] * factors).round().astype("int64")
        )

    df_comparison["Company"] = coalesce(
        df_comparison["Company_recent"], df_comparison["Company_previous"]
    )

    df_comparison = TickerResolver.resolve_ticker(df_comparison)
    df_comparison = _link_cusip_changes(df_comparison, split_factors or {})

    df_comparison["Price_per_Share"] = coalesce(
        df_comparison["Value"] / df_comparison["Shares"],
        df_comparison["Value_previous"] / df_comparison["Shares_previous"],
    )
    df_comparison["Delta_Shares"] = df_comparison["Shares"] - df_comparison["Shares_previous"]
    df_comparison["Delta_Value"] = df_comparison["Delta_Shares"] * df_comparison["Price_per_Share"]

    # Counts on two bases do not compare; express the value change in recent shares.
    rebased = df_comparison["Basis_Changed"]
    if rebased.any():
        delta_value = (
            df_comparison.loc[rebased, "Value"] - df_comparison.loc[rebased, "Value_previous"]
        )
        df_comparison.loc[rebased, "Delta_Value"] = delta_value
        df_comparison.loc[rebased, "Delta_Shares"] = (
            (delta_value / df_comparison.loc[rebased, "Price_per_Share"]).round().astype("int64")
        )

    total_portfolio_value = df_comparison["Value"].sum()
    previous_portfolio_value = df_comparison["Value_previous"].sum()
    total_delta_value = df_comparison["Delta_Value"].sum()

    total_delta = (
        total_delta_value / previous_portfolio_value * 100
        if previous_portfolio_value != 0
        else total_delta_value / total_portfolio_value * 100
    )

    df_comparison = df_comparison.sort_values(by=["Delta_Value", "Value"], ascending=[False, False])
    df_comparison["Delta"] = [
        format_percentage(change / previous * 100, True) if rebased else delta_label(shares, delta)
        for shares, delta, rebased, change, previous in zip(
            df_comparison["Shares"],
            df_comparison["Delta_Shares"],
            df_comparison["Basis_Changed"],
            df_comparison["Delta_Value"],
            df_comparison["Value_previous"],
            strict=True,
        )
    ]
    df_comparison["Portfolio%"] = (df_comparison["Value"] / total_portfolio_value * 100).map(
        format_portfolio_weight
    )
    df_comparison["Value"] = format_value_series(df_comparison["Value"])
    df_comparison["Delta_Value"] = format_value_series(df_comparison["Delta_Value"])

    total_row = _total_row(total_portfolio_value, total_delta_value, total_delta)
    return pd.concat([df_comparison[total_row.columns], total_row], ignore_index=True)


def _total_row(total_portfolio_value, total_delta_value, total_delta) -> pd.DataFrame:
    """
    Build the final comparison row, including when neither period holds any positions.
    """
    return pd.DataFrame(
        [
            {
                "CUSIP": "Total",
                "Ticker": "",
                "Company": "",
                "Shares": "",
                "Delta_Shares": "",
                "Value": format_value(total_portfolio_value),
                "Delta_Value": format_value(total_delta_value),
                "Delta": format_percentage(total_delta, True),
                "Portfolio%": format_percentage(100),
            }
        ]
    )
