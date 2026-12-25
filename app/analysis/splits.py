"""
Stock-split detection across the tracked 13F universe.

Share counts are filed as of quarter end, so a split reads as a purchase of
several times the position's own size. The price provider decides whether one
happened; the filings only pick the candidates and confirm the factor. Holder
agreement is the fallback for securities the provider cannot serve. See the
split footgun in AGENTS.md for why that order matters.
"""

import time
from collections.abc import Callable
from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.analysis.quarterly_report import SAME_BASIS_PRICE_RATIO
from app.database import get_all_quarters, load_quarterly_data
from app.stocks.utils.identifiers import is_equity_cusip
from app.utils.logger import get_logger, log_safe
from app.utils.numbers import snap_to_simple_ratio
from app.utils.pd import get_numeric_series
from app.utils.strings import get_previous_quarter, get_quarter_date

logger = get_logger(__name__)

MIN_AGREEING_HOLDERS = 3

# Holders are called agreeing within this relative distance of each other.
_AGREEMENT_TOLERANCE = 0.01

# Share ratios inside this band are ordinary trading; no split is this small.
_DEADBAND = (0.72, 1.38)

# The security's price move once the candidate factor is removed. A split
# leaves this near 1; a position that genuinely grew leaves it near the share
# ratio itself, far outside the band.
_TRUE_MOVE_BAND = (0.70, 1.50)

# Worth a provider lookup: wide on purpose, since the provider adjudicates and
# this only keeps the number of lookups down.
_CANDIDATE_TRUE_MOVE_BAND = (0.6, 1.7)

# How far the filed share basis may sit from the factor the provider reports.
# Holders that also traded across the split pull the median off it, so this is
# loose; what it has to catch is the factor no holder's share count followed.
_CONFIRMATION_BAND = (0.8, 1.25)

# A price this many times higher or lower than last quarter is worth a split lookup.
_EXTREME_FACTOR = 3.0

# How far the market's price move may sit from the filed one to be the same share basis.
_MARKET_MOVE_TOLERANCE = 0.05

# Days before a quarter end in which its last market price is looked for.
_LAST_PRICE_DAYS = 7

# Seconds between provider lookups. Yahoo throttles bulk sweeps and answers a
# throttled sweep with empty data rather than an error.
PROVIDER_PACING_SECONDS = 1.2

_REQUIRED_COLUMNS = ("CUSIP", "Shares", "Value", "Shares_previous", "Value_previous")

# Ex-dates and factors for a ticker, or None when the lookup itself failed.
SplitProvider = Callable[[str], list[tuple[date, float]] | None]

# Split-adjusted price of a ticker on the second day over the first, or None when unknown.
PriceMove = Callable[[str, date, date], float | None]


def _largest_agreeing_cluster(ratios: np.ndarray) -> np.ndarray:
    """
    Returns the largest group of share ratios lying within the agreement
    tolerance of one of its own members.
    """
    log_ratios = np.log(ratios)
    tolerance = np.log(1 + _AGREEMENT_TOLERANCE)
    memberships = [np.abs(log_ratios - centre) <= tolerance for centre in log_ratios]
    return ratios[max(memberships, key=np.count_nonzero)]


def _agreed_factor(holdings: pd.DataFrame) -> float | None:
    """
    The simple share ratio enough holders of one security agree on, or None.
    """
    candidates = holdings[(holdings["ratio"] <= _DEADBAND[0]) | (holdings["ratio"] >= _DEADBAND[1])]
    if len(candidates) < MIN_AGREEING_HOLDERS:
        return None

    cluster = _largest_agreeing_cluster(candidates["ratio"].to_numpy())
    if len(cluster) < MIN_AGREEING_HOLDERS:
        return None

    return snap_to_simple_ratio(
        float(np.exp(np.log(cluster).mean())), tolerance=_AGREEMENT_TOLERANCE
    )


def _split_factor(holdings: pd.DataFrame) -> float | None:
    """
    The split factor for one security across a quarter transition, or None when
    the holders' share ratios do not agree or the price does not confirm them.
    """
    factor = _agreed_factor(holdings)
    if factor is None:
        return None
    true_move = _price_ratio(holdings) * factor
    if not _TRUE_MOVE_BAND[0] < true_move < _TRUE_MOVE_BAND[1]:
        return None

    return factor


def _prepare(positions: pd.DataFrame) -> pd.DataFrame:
    """
    Keeps the positions held in both quarters and adds the share ratio and the
    two quarter-end prices every measure here is built from.
    """
    if positions.empty or not set(_REQUIRED_COLUMNS) <= set(positions.columns):
        return pd.DataFrame()

    held = positions.assign(
        **{
            column: pd.to_numeric(positions[column], errors="coerce")
            for column in _REQUIRED_COLUMNS[1:]
        }
    )
    held = held[
        (held["Shares"] > 0)
        & (held["Shares_previous"] > 0)
        & (held["Value"] > 0)
        & (held["Value_previous"] > 0)
    ]
    if held.empty:
        return pd.DataFrame()

    return held.assign(
        ratio=held["Shares"] / held["Shares_previous"],
        price=held["Value"] / held["Shares"],
        price_previous=held["Value_previous"] / held["Shares_previous"],
    )


def _price_ratio(holdings: pd.DataFrame) -> float:
    """
    The security's filed price over the previous quarter's.
    """
    return float(np.median(holdings["price"] / holdings["price_previous"]))


def _is_candidate(holdings: pd.DataFrame) -> bool:
    """
    True when some holder's share count moved far enough, against a price that
    moved the opposite way, for a split to be worth ruling out. A price several times
    higher or lower is always worth the question: a holder that also traded, or a stock
    that fell while it reverse split, hides the opposite moves.
    """
    moved = holdings[(holdings["ratio"] <= _DEADBAND[0]) | (holdings["ratio"] >= _DEADBAND[1])]
    if moved.empty:
        return False

    price_ratio = _price_ratio(holdings)
    if not 1 / _EXTREME_FACTOR < price_ratio < _EXTREME_FACTOR:
        return True
    true_moves = price_ratio * moved["ratio"]
    low, high = _CANDIDATE_TRUE_MOVE_BAND
    return bool(((true_moves > low) & (true_moves < high)).any())


def _is_confirmed(holdings: pd.DataFrame, factor: float) -> bool:
    """
    True when the filed share counts really moved by the factor the provider
    reports, which rejects spinoff basis adjustments and stock dividends. Those only
    ever lower the price, so for a deep reverse split it is enough that the filed price rose
    with it: a lone holder's trades can hide it in the share count.
    """
    if _DEADBAND[0] < factor < _DEADBAND[1]:
        return False
    if factor < 1 / _EXTREME_FACTOR and _price_rose_with(holdings, factor):
        return True
    agreement = float(np.median(holdings["ratio"])) / factor
    return _CONFIRMATION_BAND[0] <= agreement <= _CONFIRMATION_BAND[1]


def _price_rose_with(holdings: pd.DataFrame, factor: float) -> bool:
    """
    True when a reverse split of ``factor`` explains part of the filed price move.
    """
    price = _price_ratio(holdings)
    return factor < 1 and abs(np.log(price * factor)) < abs(np.log(price))


def _quarter_window(quarter: str) -> tuple[date, date]:
    """
    First and last calendar day of a 'YYYYQN' quarter.
    """
    end = date.fromisoformat(get_quarter_date(quarter))
    return date(end.year, end.month - 2, 1), end


def detect_splits(positions: pd.DataFrame) -> dict[str, float]:
    """
    Maps CUSIP to split factor for every security split over one quarter
    transition, given the universe's positions in both quarters.

    Expects one row per (fund, security) carrying Shares/Value and their
    _previous counterparts; securities entered or exited during the quarter are
    ignored, having no ratio to agree on.
    """
    held = _prepare(positions)
    if held.empty:
        return {}

    # Count only moved holders for eligibility, but keep every holder for the price median.
    moved = (held["ratio"] <= _DEADBAND[0]) | (held["ratio"] >= _DEADBAND[1])
    counts = held.loc[moved, "CUSIP"].value_counts()
    held = held[held["CUSIP"].isin(counts[counts >= MIN_AGREEING_HOLDERS].index)]
    factors = {}
    for cusip, holdings in held.groupby("CUSIP"):
        factor = _split_factor(holdings)
        if factor is None:
            continue
        factors[str(cusip)] = factor
        ratio = f"{factor:g}:1" if factor >= 1 else f"1:{1 / factor:g}"
        logger.info(
            "Detected %s split on %s across %s holders",
            log_safe(ratio),
            log_safe(str(cusip)),
            len(holdings),
            emoji="🔀",
        )

    return factors


def splits_for_transition(
    positions: pd.DataFrame, quarter: str, provider: SplitProvider
) -> list[dict[str, object]]:
    """
    Registry rows for the splits that took effect in ``quarter``. Only moved
    securities are looked up; the agreement fallback applies only when the
    lookup itself failed.
    """
    held = _prepare(positions)
    if held.empty:
        return []

    start, end = _quarter_window(quarter)
    rows: list[dict[str, object]] = []
    for cusip, holdings in held.groupby("CUSIP"):
        if not _is_candidate(holdings):
            continue

        tickers = holdings["Ticker"].dropna() if "Ticker" in holdings else pd.Series(dtype=str)
        ticker = str(tickers.iloc[0]) if len(tickers) else ""
        reported = provider(ticker) if ticker else None

        if reported is not None:
            within = [(day, factor) for day, factor in reported if start <= day <= end]
            if not within:
                continue
            factor = float(np.prod([factor for _, factor in within]))
            if not _is_confirmed(holdings, factor):
                continue
            effective = max(day for day, _ in within).isoformat()
            source = "yfinance"
        else:
            agreed = _split_factor(holdings)
            if agreed is None:
                continue
            factor, effective, source = agreed, "", "agreement"

        rows.append(_registry_row(quarter, effective, str(cusip), ticker, factor, source))

    return rows


def _registry_row(
    quarter: str, effective: str, cusip: str, ticker: str, factor: float, source: str
) -> dict[str, object]:
    """
    Logs one finding and returns it as a registry row.
    """
    ratio = f"{factor:g}:1" if factor >= 1 else f"1:{1 / factor:g}"
    logger.info(
        "%s split on %s (%s) in %s, via %s",
        log_safe(ratio),
        log_safe(ticker or cusip),
        log_safe(cusip),
        log_safe(quarter),
        log_safe(source),
        emoji="🔀",
    )
    return {
        "Quarter": quarter,
        "Date": effective,
        "CUSIP": cusip,
        "Ticker": ticker,
        "Factor": factor,
    }


def _cusip_changes(current: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """
    One row per (fund, security) whose position moved to another CUSIP: the only equity
    position of the ticker the fund opened and the only one it closed, as the comparison
    links them. A CUSIP some fund already filed last quarter is left out, because its
    factor would restate that fund's position too.
    """

    def held(positions: pd.DataFrame) -> pd.DataFrame:
        """
        The equity positions with shares and a ticker.
        """
        return positions[
            (positions["Shares"] > 0)
            & positions["Ticker"].fillna("").ne("")
            & positions["CUSIP"].map(is_equity_cusip)
        ]

    def missing_from(positions: pd.DataFrame, others: pd.DataFrame) -> pd.DataFrame:
        """
        Positions the same fund does not hold in ``others``, one per fund and ticker.
        """
        keys = pd.MultiIndex.from_frame(others[["Fund", "CUSIP"]])
        absent = positions[~pd.MultiIndex.from_frame(positions[["Fund", "CUSIP"]]).isin(keys)]
        return absent.drop_duplicates(subset=["Fund", "Ticker"], keep=False)

    now, before = held(current), held(previous)
    opened = missing_from(now, before)
    opened = opened[~opened["CUSIP"].isin(before["CUSIP"])]
    return opened.merge(
        missing_from(before, now), on=["Fund", "Ticker"], suffixes=("", "_previous")
    )


def factors_across_cusip_changes(
    changes: pd.DataFrame, quarter: str, provider: SplitProvider, price_move: PriceMove
) -> list[dict[str, object]]:
    """
    Registry rows, under the new CUSIP, for the securities that changed CUSIP in ``quarter``.

    A factor of 1 records that both share counts are on one basis although the price moved
    too far for the comparison to assume it. Nothing is recorded when the evidence is short
    of that (a merger ratio, a stock no longer quoted): the comparison then uses values.
    """
    held = _prepare(changes)
    if held.empty:
        return []

    start, end = _quarter_window(quarter)
    rows: list[dict[str, object]] = []
    for cusip, holdings in held.groupby("CUSIP"):
        ticker = str(holdings["Ticker"].iloc[0])
        reported = provider(ticker)
        if reported is None:
            factor, effective, source = _split_factor(holdings), "", "agreement"
        elif within := [(day, factor) for day, factor in reported if start <= day <= end]:
            factor = float(np.prod([factor for _, factor in within]))
            effective, source = max(day for day, _ in within).isoformat(), "yfinance"
            in_deadband = _DEADBAND[0] < factor < _DEADBAND[1]
            if in_deadband or not (
                _is_confirmed(holdings, factor) or _price_rose_with(holdings, factor)
            ):
                # A spin-off on the split's day is folded into the provider's factor.
                factor, source = _agreed_factor(holdings), "agreement"
        else:
            unchanged = _is_same_basis(
                holdings, lambda t=ticker: price_move(t, start - timedelta(days=1), end)
            )
            factor, effective, source = 1.0 if unchanged else None, "", "market price"
        if factor is not None:
            rows.append(_registry_row(quarter, effective, str(cusip), ticker, factor, source))
    return rows


def _is_same_basis(holdings: pd.DataFrame, market_move: Callable[[], float | None]) -> bool:
    """
    True when a price move too large for an ordinary quarter is a genuine one: the market moved
    as much, and the share counts stayed closer to unchanged than to the split it would imply.
    """
    price = _price_ratio(holdings)
    if SAME_BASIS_PRICE_RATIO[0] < price < SAME_BASIS_PRICE_RATIO[1]:
        return False
    shares = float(np.median(holdings["ratio"]))
    if abs(np.log(shares)) >= abs(np.log(shares * price)):
        return False
    market = market_move()
    return market is not None and abs(market / price - 1) <= _MARKET_MOVE_TOLERANCE


def _market_price_move(ticker: str, start: date, end: date) -> float | None:
    """
    Yahoo's split-adjusted price at ``end`` over the one at ``start``, None when either is missing.
    """
    from app.stocks.libraries.yfinance import YFinance

    prices = []
    for day in (start, end):
        try:
            price = YFinance.get_last_price_in_range(
                ticker, day - timedelta(days=_LAST_PRICE_DAYS), day
            )
        except Exception:
            logger.error("Price lookup failed for %s", log_safe(ticker), exc_info=True)
            return None
        if not price:
            return None
        prices.append(price)
    return prices[1] / prices[0]


def _paced(provider: SplitProvider, pacing: float) -> SplitProvider:
    """
    Wraps a provider so each ticker is looked up once, with lookups spaced out.
    """
    answers: dict[str, list[tuple[date, float]] | None] = {}
    next_start = 0.0

    def lookup(ticker: str) -> list[tuple[date, float]] | None:
        """
        Count time spent in the provider towards the minimum interval between starts.
        """
        nonlocal next_start
        if ticker not in answers:
            remaining = next_start - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            next_start = time.monotonic() + pacing
            answers[ticker] = provider(ticker)
        return answers[ticker]

    return lookup


def _quarter_positions(quarter: str) -> pd.DataFrame:
    """
    One row per (fund, security) for a quarter, with Value parsed to a number.
    """
    holdings = load_quarterly_data(quarter)
    if holdings.empty:
        return holdings
    return holdings.assign(
        Shares=pd.to_numeric(holdings["Shares"], errors="coerce"),
        Value=get_numeric_series(holdings["Value"]),
    )[["Fund", "CUSIP", "Ticker", "Shares", "Value"]]


def scannable_quarters(quarters: list[str] | None = None) -> list[str]:
    """
    The quarters a scan can cover, oldest first: those whose predecessor is also
    on record, since a split is visible only in the change between two filings.
    """
    known = sorted(get_all_quarters())
    wanted = sorted(set(quarters) & set(known)) if quarters else known
    return [q for q in wanted if get_previous_quarter(q) in known]


def latest_scannable_quarter() -> str | None:
    """
    The most recent quarter a scan can cover, or None when there are too few.
    """
    scannable = scannable_quarters()
    return scannable[-1] if scannable else None


def rebuild_split_registry(
    provider: SplitProvider | None = None,
    quarters: list[str] | None = None,
    funds: list[str] | None = None,
    price_move: PriceMove = _market_price_move,
) -> tuple[list[dict[str, object]], list[str]]:
    """
    Return split rows and completed transitions, including those with no splits.
    Only completed quarters may be replaced by ``save_split_factors``. Positions that
    changed CUSIP are paired by ticker and recorded under the new one.

    With ``funds``, only the securities those funds hold are looked up, though
    every holder still counts towards confirming a factor. Such a scan is
    partial: save it with ``add_split_factors``.
    """
    if provider is None:
        from app.stocks.libraries.yfinance import YFinance

        provider = YFinance.get_splits
    lookup = _paced(provider, PROVIDER_PACING_SECONDS)

    registry: list[dict[str, object]] = []
    completed: list[str] = []
    for quarter in scannable_quarters(quarters):
        current = _quarter_positions(quarter)
        previous = _quarter_positions(get_previous_quarter(quarter))
        if current.empty or previous.empty:
            continue
        paired = current.merge(previous, on=["Fund", "CUSIP"], suffixes=("", "_previous"))
        changed = _cusip_changes(current, previous)
        if funds is not None:
            paired, changed = (
                pairs[pairs["CUSIP"].isin(pairs.loc[pairs["Fund"].isin(funds), "CUSIP"])]
                for pairs in (paired, changed)
            )
        registry.extend(splits_for_transition(paired, quarter, lookup))
        registry.extend(factors_across_cusip_changes(changed, quarter, lookup, price_move))
        completed.append(quarter)
    return registry, completed


def unregistered_splits(
    detected: list[dict[str, object]], registry: dict[str, dict[str, float]]
) -> list[dict[str, object]]:
    """
    The detected splits the saved registry does not already record with the
    same factor. A non-empty result means comparisons were written on a stale
    registry and the affected quarters need regenerating.
    """
    return [
        split
        for split in detected
        if registry.get(str(split["Quarter"]), {}).get(str(split["CUSIP"])) != split["Factor"]
    ]


def unregistered_splits_for_quarter(
    quarter: str, registry: dict[str, dict[str, float]]
) -> list[dict[str, object]]:
    """
    Splits a quarter's own filings show but the registry does not record.
    Provider-free, so it costs no network: a warning, not a source.
    """
    current = _quarter_positions(quarter)
    previous = _quarter_positions(get_previous_quarter(quarter))
    if current.empty or previous.empty:
        return []

    paired = current.merge(previous, on=["Fund", "CUSIP"], suffixes=("", "_previous"))
    detected: list[dict[str, object]] = [
        {"Quarter": quarter, "CUSIP": cusip, "Factor": factor}
        for cusip, factor in detect_splits(paired).items()
    ]
    return unregistered_splits(detected, registry)


def _next_quarter(quarter: str) -> str:
    """
    The quarter label following a 'YYYYQN' one.
    """
    year, number = int(quarter[:4]), int(quarter[5:])
    return f"{year + 1}Q1" if number == 4 else f"{year}Q{number + 1}"


def factors_between(
    registry: dict[str, dict[str, float]],
    previous_quarter: str | None,
    current_quarter: str,
) -> dict[str, float]:
    """
    The split factors separating two filings, compounded over every quarter
    between them -- a fund that skips one is compared against two quarters back.
    """
    if not previous_quarter or not registry:
        return {}

    factors: dict[str, float] = {}
    quarter = _next_quarter(previous_quarter)
    while quarter <= current_quarter:
        for cusip, factor in registry.get(quarter, {}).items():
            factors[cusip] = factors.get(cusip, 1.0) * factor
        quarter = _next_quarter(quarter)
    return factors
