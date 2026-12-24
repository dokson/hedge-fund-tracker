"""
Composite 1-10 "smart score" per stock, built purely from institutional signals.

Each component is a percentile rank (0-100) across the stocks held in the
current quarter's merged view (13F plus recent 13D/G + Form 4, so fresh
non-quarterly accumulation lifts the score through the components themselves):

- Breadth: how many tracked funds hold the stock.
- Momentum: how one-sided their trading was, given how many traded. Buyers minus
  sellers over the square root of their number: 37 buyers against 35 sellers is
  almost a tie, 5 against 3 leans more, and both used to count as "two net buyers".
- Conviction: the stock's weight in the average tracked fund, funds that do not
  hold it counting as zero. In the 13Fs a purchase can only raise it and a sale only
  lower it; a later Form 4 or 13D/G also reprices the position it updates.

The composite is the mean of the three components rescaled to [1, 10]. The inputs
(``app.analysis.stocks``) count the company's own shares only: convertible bonds
are left out, ETFs get no score, and a fund's first filing is not a purchase.

Deliberately no sell-side analyst inputs, no price, and no weight or constant
tuned on backtest returns: the parts were chosen on how the score behaves (never
falls on a filed purchase, moves little when one fund is removed). Reconstructable
point-in-time, so the same formula is backtestable. Descriptive, not a forecast.
"""

import numpy as np
import pandas as pd


def _components(stock_df: pd.DataFrame) -> dict[str, pd.Series]:
    """
    The three component percentile series, keyed by their output column name: the single
    place the component definitions live. Blank for what the score does not rate.
    """
    rated = stock_df["Stock_Weight"].notna()
    buyers, sellers = stock_df["Stock_Buyer_Count"], stock_df["Stock_Seller_Count"]
    net, traders = buyers - sellers, buyers + sellers
    # Same order as net / sqrt(traders), in one division so that equal ratios tie exactly.
    lean = net * net.abs() / traders.where(traders > 0, 1)
    # Whole thousandths: a sum of decimals would break ties by the order of the funds.
    weight = np.floor(stock_df["Stock_Weight"] * 1000 + 0.5)
    return {
        "Breadth_Score": _percentile(stock_df["Stock_Holder_Count"].where(rated)),
        "Momentum_Score": _percentile(lean.where(rated)),
        "Conviction_Score": _percentile(weight),
    }


def score_core(stock_df: pd.DataFrame) -> pd.Series:
    """
    The 1-10 composite from the institutional percentiles: the point-in-time
    core the backtest screens on, mirrored on the fly by ``lib/smartScore.ts``.
    """
    return 1 + 9 * pd.concat(_components(stock_df).values(), axis=1).mean(axis=1) / 100


def _percentile(series: pd.Series) -> pd.Series:
    """
    Percentile rank (0-100) preserving NaN for missing observations.
    """
    return series.rank(pct=True) * 100
