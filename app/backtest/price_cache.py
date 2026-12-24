import csv
import math
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import TypeIs

import app.database as _db
from app.stocks.lookup_status import tracking
from app.utils.logger import get_logger
from app.utils.pd import atomic_write_rows

logger = get_logger(__name__)

CACHE_DIR = "__pricecache__"
CACHE_FILE = "prices.csv"
_FIELDNAMES = ["ticker", "date", "price"]
# A lookup still empty this long after its date is treated as permanent (a
# delisted or unknown symbol), recorded as a blank-price row and never retried.
MISS_SETTLE_DAYS = 7


def _is_valid_price(price: float | None) -> TypeIs[float]:
    """
    True for a finite, strictly positive quote; anything else is a failed lookup.
    """
    return price is not None and math.isfinite(price) and price > 0


def load_delisted_prices() -> dict[tuple[str, str], float]:
    """
    The committed (ticker, date) -> price quotes of acquired or delisted stocks
    no provider serves any more (``delisted_prices.csv``), empty when absent.
    """
    path = _db._safe_db_join(_db.DELISTED_PRICES_FILE)
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {(r["Ticker"], r["Date"]): float(r["Price"]) for r in csv.DictReader(handle)}


def forget_prices(tickers: set[str], path: Path | None = None) -> None:
    """
    Drops the cached prices of tickers that now name another company.
    """
    path = path or Path(CACHE_DIR) / CACHE_FILE
    if not path.exists():
        return
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    kept = [row for row in rows if row["ticker"] not in tickers]
    if len(kept) < len(rows):
        atomic_write_rows(path, _FIELDNAMES, kept)


class PriceCache:
    """
    Persistent (ticker, date) -> price cache backing the backtest price lookups.

    Caching makes a full regeneration near-instant: changing the tracked-fund list
    reshuffles screen membership but reuses every cached price. Providers restate a
    stock's past prices after each split, so the two prices of a window are stored for
    that window and fetched together, never compared with one fetched months apart. Misses fall through to the injected fetcher. A failed lookup for a
    date older than MISS_SETTLE_DAYS is recorded too (blank price), because a
    historical price that no provider has will not appear later; a recent miss,
    or one where a provider could not answer (``app.stocks.lookup_status``), is
    retried on the next run. ``delisted_prices.csv`` is consulted before
    everything else, recorded misses included.
    """

    def __init__(
        self,
        path: Path | str | None = None,
        fetch_fn: Callable[[str, date], float | None] | None = None,
        range_fetch_fn: Callable[[str, date, date], float | None] | None = None,
        today_fn: Callable[[], date] = date.today,
        delisted: dict[tuple[str, str], float] | None = None,
    ) -> None:
        """
        Load any existing cache file and store the fallback price fetchers.
        """
        self._path = Path(path) if path is not None else Path(CACHE_DIR) / CACHE_FILE
        self._fetch_fn = fetch_fn
        self._range_fetch_fn = range_fetch_fn or self._default_range_fetch_fn
        self._today_fn = today_fn
        self._delisted = load_delisted_prices() if delisted is None else delisted
        self._misses: set[tuple[str, str]] = set()
        self._cache: dict[tuple[str, str], float] = self._load()

    @staticmethod
    def _default_range_fetch_fn(ticker: str, start: date, end: date) -> float | None:
        """
        Default last-bar-in-range lookup via the project's free price-fetch chain.
        """
        from app.stocks.price_fetcher import PriceFetcher

        return PriceFetcher.get_last_price_in_range(ticker, start, end)

    def _load(self) -> dict[tuple[str, str], float]:
        """
        Read the persisted cache file into memory, skipping malformed rows.
        """
        cache: dict[tuple[str, str], float] = {}
        if not self._path.exists():
            return cache
        with self._path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                value = row.get("price")
                if value == "" and row.get("ticker") and row.get("date"):
                    self._misses.add((row["ticker"], row["date"]))
                    continue
                if not value:
                    continue
                try:
                    price = float(value)
                    key = (row["ticker"], row["date"])
                except ValueError, KeyError:
                    continue
                if _is_valid_price(price):
                    cache[key] = price
        return cache

    def _append(self, ticker: str, day_iso: str, price: float | None) -> None:
        """
        Append one resolved price, or a blank settled miss, to the on-disk cache.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not self._path.exists()
        with self._path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=_FIELDNAMES, quoting=csv.QUOTE_ALL, lineterminator="\n"
            )
            if write_header:
                writer.writeheader()
            writer.writerow(
                {"ticker": ticker, "date": day_iso, "price": "" if price is None else price}
            )

    def _record_miss(self, ticker: str, key_day: str, last_day: date) -> None:
        """
        Remember a failed lookup once its date is old enough to be final.
        """
        if (self._today_fn() - last_day) <= timedelta(days=MISS_SETTLE_DAYS):
            return
        self._misses.add((ticker, key_day))
        self._append(ticker, key_day, None)

    @staticmethod
    def _key_day(day: date, window_end: date | None) -> str:
        """
        The stored form of a day, with the window it belongs to.
        """
        return day.isoformat() if window_end is None else f"{day}@{window_end}"

    def get(self, ticker: str, day: date, *, window_end: date | None = None) -> float | None:
        """
        Look up a daily price, kept for the window it opens or closes when one is given.
        A cold entry also warms the exit when Yahoo can supply both.
        """
        day_iso = day.isoformat()
        if (ticker, day_iso) in self._delisted:
            return self._delisted[ticker, day_iso]
        key_day = self._key_day(day, window_end)
        key = (ticker, key_day)
        if key in self._cache:
            return self._cache[key]
        if key in self._misses:
            return None
        exit_quote = None
        with tracking() as status:
            if self._fetch_fn is not None:
                price = self._fetch_fn(ticker, day)
            else:
                from app.stocks.libraries.yfinance import ExitQuote
                from app.stocks.price_fetcher import PriceFetcher

                if window_end is not None and day < window_end:
                    end_key = (ticker, self._key_day(window_end, window_end))
                    if (
                        (ticker, window_end.isoformat()) not in self._delisted
                        and end_key not in self._cache
                        and end_key not in self._misses
                    ):
                        exit_quote = ExitQuote(window_end)
                price = PriceFetcher.get_avg_price(ticker, day, exit_quote=exit_quote)
        if not _is_valid_price(price):
            if not status.failed:
                self._record_miss(ticker, key_day, day)
            return None
        self._cache[key] = price
        self._append(ticker, key_day, price)
        # An absent exit bar is not a miss: its own full chain must still run.
        if exit_quote is not None and _is_valid_price(exit_quote.price):
            end_iso = self._key_day(exit_quote.day, window_end)
            self._cache[ticker, end_iso] = exit_quote.price
            self._append(ticker, end_iso, exit_quote.price)
        return price

    def last_in_range(self, ticker: str, start: date, end: date) -> float | None:
        """
        Return the last bar's price in (start, end], cached per (ticker, window).
        """
        # Earlier manual quotes are quarter-end closes, not the last trade.
        traded = max((day for name, day in self._delisted if name == ticker), default=None)
        if traded is not None and start < date.fromisoformat(traded) <= end:
            return self._delisted[(ticker, traded)]
        # The window key never parses as a date, so it cannot shadow a daily price.
        key_day = f"{start.isoformat()}..{end.isoformat()}"
        key = (ticker, key_day)
        if key in self._cache:
            return self._cache[key]
        if key in self._misses:
            return None
        with tracking() as status:
            price = self._range_fetch_fn(ticker, start, end)
        if not _is_valid_price(price):
            if not status.failed:
                self._record_miss(ticker, key_day, end)
            return None
        self._cache[key] = price
        self._append(ticker, key_day, price)
        return price
