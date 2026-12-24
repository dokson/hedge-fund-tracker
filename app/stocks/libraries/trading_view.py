import re
from datetime import date
from typing import ClassVar

from curl_cffi.requests.exceptions import RequestException

from app.stocks.libraries.base_library import IdentityProvider, PriceProvider
from app.stocks.libraries.tradingview_ws import fetch_bars
from app.stocks.lookup_status import note_provider_failure
from app.stocks.utils.browser_http import browser_get
from app.stocks.utils.identifiers import cusip_to_isin, normalize_ticker
from app.utils.logger import get_logger, log_safe
from app.utils.strings import format_string

# TradingView's symbol_search wraps matched substrings with <em>...</em> tags when
# the query is a free-text name (highlight markup). Strip them before persisting.
_EM_TAGS = re.compile(r"</?em>")

logger = get_logger(__name__)


class TradingView(IdentityProvider, PriceProvider):
    """
    Client for searching stock information using TradingView.

    For CUSIP→ticker/company lookups, calls the public symbol_search endpoint with the
    derived US ISIN. Prices come from the chart WebSocket; a failed connection raises,
    so that PriceFetcher does not take it for a symbol without prices.
    """

    EXCHANGES = ["NASDAQ", "NYSE", "AMEX", "ARCA", "BATS", "OTC", "TSX", "TSXV"]
    US_EXCHANGES = {"NASDAQ", "NYSE", "AMEX", "ARCA", "BATS", "OTC", "NYSE Arca", "CBOE"}
    SYMBOL_SEARCH_URL = "https://symbol-search.tradingview.com/symbol_search/"
    SYMBOL_SEARCH_HEADERS = {
        "Referer": "https://www.tradingview.com/",
        "Origin": "https://www.tradingview.com",
        "Accept": "application/json",
    }
    SYMBOL_SEARCH_TIMEOUT = 8

    # Period -> (bar interval, number of bars).
    PERIOD_TO_BARS: ClassVar[dict[str, tuple[str, int]]] = {
        "ytd": ("1D", 260),
        "1y": ("1D", 260),
        "2y": ("1D", 520),
        "3y": ("1W", 160),
        "5y": ("1W", 260),
        "10y": ("1M", 120),
        "max": ("1M", 240),
    }

    @staticmethod
    def _search_by_text(query: str) -> list[dict]:
        """
        Calls the TradingView symbol_search endpoint with an arbitrary query string
        (ISIN or company name) and returns the raw symbols list, or an empty list on
        network/HTTP/JSON failure.
        """
        params = {"text": query, "hl": "1", "lang": "en", "domain": "production"}
        try:
            response = browser_get(
                TradingView.SYMBOL_SEARCH_URL,
                params=params,
                headers=TradingView.SYMBOL_SEARCH_HEADERS,
                timeout=TradingView.SYMBOL_SEARCH_TIMEOUT,
            )
        except RequestException:
            logger.warning("TradingView: network error during symbol_search", exc_info=True)
            return []

        if not response.ok:
            logger.warning("TradingView: symbol_search HTTP %s", response.status_code)
            return []

        try:
            payload = response.json()
        except ValueError:
            return []

        symbols = payload.get("symbols") if isinstance(payload, dict) else payload
        if not symbols:
            return []
        # Strip <em>...</em> highlight markup from symbol and description fields.
        for entry in symbols:
            for field in ("symbol", "description"):
                value = entry.get(field)
                if isinstance(value, str):
                    entry[field] = _EM_TAGS.sub("", value)
        return symbols

    @staticmethod
    def _first_us_match(symbols: list[dict]) -> dict | None:
        """
        Returns the first symbol listed on a recognised US exchange, or None.
        """
        for entry in symbols:
            if entry.get("exchange") in TradingView.US_EXCHANGES:
                return entry
        return None

    @staticmethod
    def _symbol_search(cusip: str, company_name: str | None = None) -> dict | None:
        """
        Resolves a CUSIP to a US-listed TradingView symbol. Searches first by the
        derived US ISIN; if that yields only non-US listings, retries the search
        using the *description* of the first non-US match — that description carries
        the current company name (which handles renames, e.g. Ekso Bionics → ChronoScale,
        where the SEC 13F still lists the stale name).

        Returns None when no US listing can be found. Accepting a non-US listing as
        the canonical ticker would silently corrupt stocks.csv. The company_name
        argument is accepted for API compatibility but currently unused — the TV
        non-US description is a more reliable source of the current name than a
        possibly-stale 13F filing.
        """
        del company_name  # tolerated for chain interface; intentionally not used
        try:
            isin = cusip_to_isin(cusip)
        except ValueError:
            return None

        isin_results = TradingView._search_by_text(isin)
        us_match = TradingView._first_us_match(isin_results)
        if us_match:
            return us_match

        if not isin_results:
            return None

        description = isin_results[0].get("description")
        if not description:
            return None

        name_results = TradingView._search_by_text(description)
        return TradingView._first_us_match(name_results)

    @staticmethod
    def get_company(cusip: str, **kwargs) -> str | None:
        """
        Returns the formatted company description for a given CUSIP, or None.
        """
        match = TradingView._symbol_search(cusip, company_name=kwargs.get("company_name"))
        if not match:
            return None
        description = match.get("description")
        if not description:
            return None
        return format_string(description)

    @staticmethod
    def get_ticker(cusip: str, **kwargs) -> str | None:
        """
        Returns the ticker for a given CUSIP, or None if no match is found.
        """
        match = TradingView._symbol_search(cusip, company_name=kwargs.get("company_name"))
        if not match:
            return None
        symbol = match.get("symbol")
        if not symbol:
            return None
        return normalize_ticker(symbol) or None

    @staticmethod
    def get_current_price(ticker: str, **kwargs) -> float | None:
        """
        Gets the current (or latest closing) market price for a ticker.
        """
        bars = fetch_bars(ticker, "1D", 2, TradingView.EXCHANGES)
        return bars[-1].close if bars else None

    @staticmethod
    def get_history(ticker: str, period: str = "5y", **kwargs) -> list[dict] | None:
        """
        Gets OHLC price history for a ticker over the requested period, oldest first.

        Args:
            ticker (str): The stock ticker.
            period (str): A period string ("ytd", "1y", "3y", "5y", "10y", "max").

        Returns:
            list[dict] | None: One dict per bar with its ISO date and prices, or None without data.
        """
        interval, count = TradingView.PERIOD_TO_BARS.get(period, ("1M", 60))
        bars = fetch_bars(ticker, interval, count, TradingView.EXCHANGES)
        if period == "ytd":
            year_start = date.today().replace(month=1, day=1)
            bars = [bar for bar in bars if bar.day >= year_start]
        return [
            {
                "date": bar.day.isoformat(),
                "open": round(bar.open, 4),
                "high": round(bar.high, 4),
                "low": round(bar.low, 4),
                "close": round(bar.close, 4),
            }
            for bar in bars
        ] or None

    @staticmethod
    def get_avg_price(ticker: str, date_obj: date, **kwargs) -> float | None:
        """
        Gets the average daily price, (High + Low) / 2, for a ticker on a specific date.
        A non-trading day resolves to the last trading day before it.
        """
        count = max(1, (date.today() - date_obj).days + 1)
        bars = fetch_bars(ticker, "1D", count, TradingView.EXCHANGES)
        for bar in reversed(bars):
            if bar.day <= date_obj:
                return round((bar.high + bar.low) / 2, 2)
        if bars:
            note_provider_failure()
            logger.warning(
                "TradingView: No data for %s at or before %s.", log_safe(ticker), date_obj
            )
        return None
