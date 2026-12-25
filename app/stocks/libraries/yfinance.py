import logging
import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from typing import cast

import pandas as pd
import yfinance as yf
from curl_cffi.requests.exceptions import RequestException
from tenacity import retry, stop_after_attempt, wait_exponential
from yfinance.exceptions import YFRateLimitError, YFTickerMissingError

from app.stocks.libraries.base_library import IdentityProvider, PriceProvider
from app.stocks.lookup_status import note_provider_failure
from app.stocks.utils.browser_http import browser_get
from app.utils.logger import get_logger, log_safe
from app.utils.metrics import PRICE_RATE_LIMITED

logger = get_logger(__name__)

# Silence yfinance logger
logging.getLogger("yfinance").setLevel(logging.CRITICAL)


_MAX_DAILY_MOVE = 10


@dataclass(slots=True)
class ExitQuote:
    """
    Optional second daily quote from a window's primary Yahoo download.
    """

    day: date
    price: float | None = None


def _daily_bars(ticker: str, start: date, end: date) -> pd.DataFrame | None:
    """
    Get one symbol's bars without yf.download folding request failures into an empty frame.
    """
    try:
        bars = yf.Ticker(YFinance._sanitize_ticker(ticker)).history(
            start=start, end=end, auto_adjust=False, actions=False, raise_errors=True
        )
    except YFTickerMissingError:
        return None
    if bars.empty:
        return bars
    # Yahoo at times restates only part of a series for a later split (NFE went from 1.16 to 63
    # overnight): its two ends are not comparable, so another provider must answer.
    middle = (bars["High"] + bars["Low"]) / 2
    move = middle / middle.shift()
    if ((move > _MAX_DAILY_MOVE) | (move < 1 / _MAX_DAILY_MOVE)).any():
        logger.warning("YFinance: %s mixes two share bases; ignored.", log_safe(ticker))
        return None
    return bars


def _last_average(bars: pd.DataFrame) -> float | None:
    """
    The rounded high/low midpoint of the last available bar.
    """
    if bars.empty:
        return None
    return round((bars["High"].iloc[-1].item() + bars["Low"].iloc[-1].item()) / 2, 2)


class YFinance(IdentityProvider, PriceProvider):
    """
    Looks up stock identifiers and prices using yfinance.
    """

    # A preferred share written without separators (QXOPB): base, "P", series letter.
    PREFERRED_TICKER = re.compile(r"^([A-Z]{3,4})P([A-Z])$")
    # Days to look back so a non-trading requested date falls onto the prior trading day.
    AVG_PRICE_LOOKBACK_DAYS = 7

    @staticmethod
    def _sanitize_ticker(ticker: str) -> str:
        """
        Writes a share class as Yahoo does (BRK.B is BRK-B).
        """
        return ticker.replace(".", "-")

    @staticmethod
    def _fallback_tickers(ticker: str) -> list[str]:
        """
        Yahoo's own form (QXO-PB) of a preferred share stored without separators (QXOPB).
        Never a Toronto or Vancouver symbol: it quotes Canadian dollars, and for a US stock
        that no longer trades it is another company (K.TO is Kinross Gold, not Kellanova).
        """
        preferred = YFinance.PREFERRED_TICKER.match(ticker)
        return [f"{preferred[1]}-P{preferred[2]}"] if preferred else []

    @staticmethod
    def get_company(cusip: str, **kwargs) -> str | None:
        """
        Searches for a company name for a given ticker using the yfinance library.

        Args:
            cusip (str): The CUSIP of the stock.
            ticker (str): The stock ticker.

        Returns:
            str | None: The company name if found, otherwise None.
        """
        ticker = kwargs.get("ticker")
        ticker = YFinance.get_ticker(cusip) if not ticker else YFinance._sanitize_ticker(ticker)

        if not ticker:
            logger.warning("YFinance: No ticker resolved for CUSIP %s.", log_safe(cusip))
            return None

        try:
            stock_info = yf.Ticker(ticker).info
            company_name = stock_info.get("longName") or stock_info.get("shortName", "")
            if company_name:
                return re.sub(r"[.,]", "", company_name)
            logger.warning("YFinance: No company found for CUSIP %s.", log_safe(cusip))
            return None
        except Exception:
            logger.error(
                "Failed to get company for Ticker %s using YFinance",
                log_safe(ticker),
                exc_info=True,
            )
            return None

    @staticmethod
    def get_classification(ticker: str) -> dict | None:
        """
        Returns {sector, industry} for a ticker using yfinance's info payload, or
        None when the ticker is empty, both fields are absent, or yfinance raises.

        Returns Yahoo Finance's sector and industry strings (~11 sectors, ~150
        industries); their empirical hierarchy is captured in
        database/sector_hierarchy.csv after the classification backfill.
        """
        if not ticker:
            return None

        try:
            info = yf.Ticker(YFinance._sanitize_ticker(ticker)).info
        except Exception:
            logger.error(
                "Failed to get classification for Ticker %s using YFinance",
                log_safe(ticker),
                exc_info=True,
            )
            return None

        # ETFs do not expose sector/industry the way equities do — group them under
        # a synthetic "ETF" bucket so they remain filterable in stocks.csv.
        if info.get("quoteType") == "ETF":
            return {"sector": "ETF", "industry": "ETF"}

        sector = info.get("sector")
        industry = info.get("industry")
        if not sector and not industry:
            return None
        return {"sector": sector or None, "industry": industry or None}

    @staticmethod
    def get_ticker(cusip: str, **kwargs) -> str | None:
        """
        Searches for a ticker for a given CUSIP by querying the Yahoo Finance search API.

        Args:
            cusip (str): The CUSIP of the stock.

        Returns:
            str | None: The ticker symbol if found, otherwise None.
        """
        url = "https://query1.finance.yahoo.com/v1/finance/search"
        try:
            response = browser_get(url, params={"q": cusip})
            response.raise_for_status()
            data = response.json()

            quotes = data.get("quotes", [])
            for quote in quotes:
                symbol = quote.get("symbol")
                if symbol:
                    return symbol
            logger.warning("YFinance: No ticker found for CUSIP %s.", log_safe(cusip))
            return None
        except RequestException, ValueError:
            logger.error(
                "Failed to get ticker for CUSIP %s using YFinance", log_safe(cusip), exc_info=True
            )
            return None

    @staticmethod
    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        reraise=True,
        before_sleep=lambda retry_state: logger.progress(
            "Retrying get_avg_price for %s (attempt #%d)...",
            log_safe(retry_state.args[0]),
            retry_state.attempt_number,
        ),
    )
    def get_avg_price(
        ticker: str, date_obj: date, *, exit_quote: ExitQuote | None = None, **kwargs
    ) -> float | None:
        """
        Gets the average daily price for a ticker on a specific date using the yfinance library.
        The average price is calculated as (High + Low) / 2.
        If the requested date is not a trading day, the most recent trading day at or before it
        is used; if no data exists in the lookback window, returns None.

        Args:
            ticker (str): The stock ticker.
            date (date): The date for which to fetch the price.

        Returns:
            float | None: The average price if found, otherwise None.
        """

        def _get_single_avg_price(t: str) -> float | None:
            """
            Average the High/Low of the last bar at or before the date for one symbol.
            """
            # A suffix fallback must never displace the primary symbol at exit.
            extra = exit_quote if t == ticker else None
            lookback = timedelta(days=YFinance.AVG_PRICE_LOOKBACK_DAYS)
            price_data = _daily_bars(
                t, date_obj - lookback, (extra.day if extra else date_obj) + timedelta(days=1)
            )
            if price_data is None or price_data.empty:
                return None
            if extra is None:
                return _last_average(price_data)

            # Use local calendar dates even when the lookback crosses a daylight-saving change.
            tz = cast(pd.DatetimeIndex, price_data.index).tz
            start, end = pd.Timestamp(date_obj - lookback, tz=tz), pd.Timestamp(date_obj, tz=tz)
            price = _last_average(price_data.loc[start:end])
            if price is not None:
                start = pd.Timestamp(extra.day - lookback, tz=tz)
                extra.price = _last_average(price_data.loc[start : pd.Timestamp(extra.day, tz=tz)])
            return price

        try:
            # Try original ticker first
            price = _get_single_avg_price(ticker)
            if price is not None:
                return price

            for fallback_ticker in YFinance._fallback_tickers(ticker):
                try:
                    logger.progress(
                        "YFinance: Trying fallback %s for %s...",
                        log_safe(fallback_ticker),
                        log_safe(ticker),
                    )
                    price = _get_single_avg_price(fallback_ticker)
                    if price is not None:
                        return price
                except YFRateLimitError:
                    raise
                except Exception:
                    note_provider_failure()

            logger.warning("YFinance: No price for %s at or before %s.", log_safe(ticker), date_obj)
            return None
        except Exception as e:
            logger.error(
                "Failed to get price for Ticker %s on %s using YFinance",
                log_safe(ticker),
                date_obj,
                exc_info=True,
            )
            raise e

    @staticmethod
    def get_last_price_in_range(ticker: str, start: date, end: date, **kwargs) -> float | None:
        """
        Gets the average (High + Low) / 2 of the last bar strictly after `start` and at
        or before `end`, with one download over the whole range. Returns None when the
        ticker has no bar inside it.
        """

        def _get_single_last_price(t: str) -> float | None:
            """
            Average the High/Low of the last bar in (start, end] for one symbol.
            """
            price_data = _daily_bars(t, start + timedelta(days=1), end + timedelta(days=1))
            return _last_average(price_data) if price_data is not None else None

        price = _get_single_last_price(ticker)
        if price is not None:
            return price
        for fallback_ticker in YFinance._fallback_tickers(ticker):
            try:
                price = _get_single_last_price(fallback_ticker)
            except YFRateLimitError:
                raise
            except Exception:
                note_provider_failure()
                continue
            if price is not None:
                return price
        return None

    @staticmethod
    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        reraise=True,
        before_sleep=lambda retry_state: logger.progress(
            f"Retrying get_current_price for {retry_state.args[0]} (attempt #{retry_state.attempt_number})..."
        ),
    )
    def get_current_price(ticker: str, **kwargs) -> float | None:
        """
        Gets the current market price for a ticker using the yfinance library.

        Args:
            ticker (str): The stock ticker.

        Returns:
            float | None: The current price if found, otherwise None.
        """
        try:
            search_ticker = YFinance._sanitize_ticker(ticker)
            stock = yf.Ticker(search_ticker)
            price = stock.info.get("currentPrice")

            if price is None:
                for fallback_ticker in YFinance._fallback_tickers(ticker):
                    try:
                        logger.progress(
                            f"YFinance: Trying current price fallback {fallback_ticker} for {ticker}..."
                        )
                        price = yf.Ticker(fallback_ticker).info.get("currentPrice")
                        if price is not None:
                            break
                    except Exception:
                        continue

            return float(price) if price is not None else None
        except Exception as e:
            logger.error(
                "Failed to get current price for Ticker %s using YFinance",
                log_safe(ticker),
                exc_info=True,
            )
            raise e

    @staticmethod
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        reraise=True,
        before_sleep=lambda retry_state: logger.progress(
            f"Retrying get_stocks_info for {retry_state.args[0]} (attempt #{retry_state.attempt_number})..."
        ),
    )
    def get_stocks_info(
        tickers: list[str], *, known_industries: Collection[str] = ()
    ) -> dict[str, dict]:
        """
        Gets the current market prices and sector information for a list of tickers efficiently.

        Args:
            tickers (list[str]): A list of stock tickers.
            known_industries: Tickers for which the caller only needs a price.

        Returns:
            dict[str, dict]: A dictionary mapping tickers to their info (price, sector, industry).
                            Example: {'AAPL': {'price': 150.25, 'sector': 'Technology',
                                               'industry': 'Consumer Electronics'}}
        """
        if not tickers:
            return {}

        # Create a mapping between sanitized and original tickers
        ticker_map = {YFinance._sanitize_ticker(t): t for t in tickers}
        sanitized_tickers = list(ticker_map.keys())

        stocks_info = {}

        try:
            data = yf.download(
                tickers=sanitized_tickers,
                period="1d",
                interval="1m",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=2,  # type: ignore[arg-type]  # yfinance documents bool | int, infers bool.
            )

            data_to_use = None if data is None else data

            for sanitized, original in ticker_map.items():
                try:
                    if data_to_use is None:
                        continue
                    ticker_data = (
                        data_to_use if len(sanitized_tickers) == 1 else data_to_use[sanitized]
                    )

                    if ticker_data is None or ticker_data.empty:
                        continue
                    price = ticker_data["Close"].dropna().iloc[-1].item()
                    stocks_info[original] = {
                        "price": float(price),
                        "sector": None,
                        "industry": None,
                    }
                except YFRateLimitError:
                    raise
                except Exception:
                    continue

            for sanitized, original in ticker_map.items():
                if original in stocks_info and original in known_industries:
                    continue
                try:
                    stock = yf.Ticker(sanitized)
                    industry = stock.info.get("industry")
                    sector = stock.info.get("sector") or industry

                    if original in stocks_info:
                        stocks_info[original]["sector"] = sector
                        stocks_info[original]["industry"] = industry
                    else:
                        # Price fallback
                        logger.progress("Getting current price for %s...", log_safe(original))
                        price = YFinance.get_current_price(original)
                        if price:
                            stocks_info[original] = {
                                "price": price,
                                "sector": sector,
                                "industry": industry,
                            }
                except YFRateLimitError:
                    raise
                except Exception:
                    continue

            return stocks_info
        except YFRateLimitError:
            # Escape the per-ticker loops so the outer retry backs off instead
            # of silently recording every remaining ticker as a data gap.
            PRICE_RATE_LIMITED.labels(provider="YFinance").inc()
            logger.warning("YFinance rate limit hit during bulk info fetch: backing off.")
            raise
        except Exception as e:
            logger.error("Failed to get stock info using YFinance", exc_info=True)
            raise e

    PERIOD_TO_INTERVAL = {
        "ytd": "1d",
        "1y": "1d",
        "2y": "1d",
        "3y": "1wk",
        "5y": "1wk",
        "10y": "1mo",
        "max": "1mo",
    }

    @staticmethod
    def get_shares_outstanding(ticker: str) -> int | None:
        """
        Gets the number of shares outstanding of the listed line, or None when
        the lookup fails or reports nothing usable.

        For a depositary receipt this counts the receipts, not the underlying
        foreign shares, which is what makes it usable as the unit reference for
        a filing that reports the underlying.

        Args:
            ticker (str): The stock ticker.

        Returns:
            int | None: Shares outstanding, or None when unavailable.
        """
        try:
            outstanding = yf.Ticker(YFinance._sanitize_ticker(ticker)).info.get("sharesOutstanding")
        except Exception:
            logger.error(
                "YFinance: shares-outstanding lookup failed for %s", log_safe(ticker), exc_info=True
            )
            return None

        if not outstanding or outstanding <= 0:
            return None
        return int(outstanding)

    @staticmethod
    def get_splits(ticker: str) -> list[tuple[date, float]] | None:
        """
        Gets the stock-split history for a ticker, oldest first.

        Returns None when the lookup fails, which a caller must not read as
        "never split": a delisted or unknown symbol fails the same way.

        Args:
            ticker (str): The stock ticker.

        Returns:
            list[tuple[date, float]] | None: (ex-date, factor) pairs, or None on failure.
        """
        try:
            splits = yf.Ticker(YFinance._sanitize_ticker(ticker)).splits
        except Exception:
            logger.error("YFinance: split lookup failed for %s", log_safe(ticker), exc_info=True)
            return None

        if splits is None or splits.empty:
            return []
        ex_dates = pd.DatetimeIndex(splits.index)
        return [
            (timestamp.date(), float(factor))
            for timestamp, factor in zip(ex_dates, splits.to_numpy(), strict=True)
        ]

    @staticmethod
    def get_history(ticker: str, period: str = "5y", **kwargs) -> list[dict] | None:
        """
        Gets OHLC price history for a ticker over the requested period.

        The bar interval scales with the period to keep ~150–260 points:
        daily for short ranges (<= 2y), weekly for mid (3–5y), monthly for long (10y/max).

        Args:
            ticker (str): The stock ticker.
            period (str): yfinance period string ("1y", "3y", "5y", "10y", "max", ...).

        Returns:
            list[dict] | None: List of {"date", "open", "high", "low", "close"}, or None on failure.
        """
        interval = YFinance.PERIOD_TO_INTERVAL.get(period, "1mo")
        try:
            search_ticker = YFinance._sanitize_ticker(ticker)
            history = yf.Ticker(search_ticker).history(
                period=period, interval=interval, auto_adjust=False
            )

            required = {"Open", "High", "Low", "Close"}
            if history is None or history.empty or not required.issubset(history.columns):
                return None

            points = []
            for idx, row in history.iterrows():
                o, h, low, c = row.get("Open"), row.get("High"), row.get("Low"), row.get("Close")
                if any(v is None or v != v for v in (o, h, low, c)):
                    continue
                # The values are validated as non-None above; narrow for the type-checker.
                assert o is not None and h is not None and low is not None and c is not None
                # idx is a Timestamp at runtime (DatetimeIndex), but DataFrame.iterrows()
                # widens its static type to Hashable. Narrow with isinstance so pyright
                # accepts .strftime without a `# type: ignore`.
                if not isinstance(idx, pd.Timestamp):
                    continue
                date_str = idx.strftime("%Y-%m-%d")
                points.append(
                    {
                        "date": date_str,
                        "open": round(float(o), 4),
                        "high": round(float(h), 4),
                        "low": round(float(low), 4),
                        "close": round(float(c), 4),
                    }
                )
            return points or None
        except YFRateLimitError:
            raise
        except Exception:
            note_provider_failure()
            logger.error(
                "Failed to get history for Ticker %s using YFinance",
                log_safe(ticker),
                exc_info=True,
            )
            return None
