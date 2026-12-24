from datetime import date, timedelta

from app.stocks.libraries.base_library import FinanceLibrary
from app.stocks.lookup_status import failed_response, note_provider_failure
from app.stocks.utils.browser_http import browser_get
from app.utils.logger import get_logger
from app.utils.metrics import PRICE_LOOKUP_FAILURES

logger = get_logger(__name__)


class Nasdaq(FinanceLibrary):
    """
    Client for fetching stock prices from the Nasdaq API.
    Covers stocks, ETFs, and mutual funds that yfinance/TradingView may miss.
    """

    BASE_URL = "https://api.nasdaq.com/api/quote"
    ASSET_CLASSES = ["mutualfunds"]

    SYMBOL_CHANGE_URL = "https://api.nasdaq.com/api/quote/list-type-extended/symbolchangehistory"

    @staticmethod
    def get_symbol_changes() -> list[dict]:
        """
        Fetches the list of recent ticker symbol changes from the NASDAQ API.
        Returns a list of dicts with 'oldSymbol', 'newSymbol', and 'companyName' keys.
        """
        try:
            data = browser_get(Nasdaq.SYMBOL_CHANGE_URL).json().get("data")
            if not data:
                return []
            return data.get("symbolChangeHistoryTable", {}).get("rows", [])
        except Exception:
            # Don't fail the caller (admin endpoint / CLI) on a NASDAQ hiccup, but
            # don't swallow it silently either — surface it for diagnosis.
            logger.warning("Failed to fetch NASDAQ symbol changes", exc_info=True)
            return []

    @staticmethod
    def get_ticker(cusip: str, **kwargs) -> str | None:
        """
        Not supported by the Nasdaq API.
        """
        return None

    @staticmethod
    def get_company(cusip: str, **kwargs) -> str | None:
        """
        Not supported by the Nasdaq API.
        """
        return None

    @staticmethod
    def _historical_rows(ticker: str, start: date, end: date, limit: int) -> list[dict[str, str]]:
        """
        Fetches the daily rows between two dates, newest first, from every asset class.
        Returns an empty list when there is no data or the request fails.
        """
        rows: list[dict[str, str]] = []
        for asset_class in Nasdaq.ASSET_CLASSES:
            url = (
                f"{Nasdaq.BASE_URL}/{ticker}/historical?assetclass={asset_class}"
                f"&fromdate={start.isoformat()}&todate={end.isoformat()}&limit={limit}"
            )
            try:
                response = browser_get(url)
                if failed_response("Nasdaq", response.status_code):
                    continue
                payload = response.json()
                if failed_response("Nasdaq", payload.get("status", {}).get("rCode")):
                    continue
                data = payload["data"]
                if data:
                    rows.extend(data.get("tradesTable", {}).get("rows") or [])
            except Exception:
                note_provider_failure()
                PRICE_LOOKUP_FAILURES.labels(provider="Nasdaq").inc()
        return rows

    @staticmethod
    def _fetch_historical(ticker: str, date_obj: date) -> dict[str, str] | None:
        """
        Fetches a single day of historical data from the Nasdaq API.
        Returns the row of that exact date, or None.
        """
        expected_date = date_obj.strftime("%m/%d/%Y")
        rows = Nasdaq._historical_rows(ticker, date_obj, date_obj + timedelta(days=1), limit=5)
        return next((row for row in rows if row.get("date") == expected_date), None)

    @staticmethod
    def _parse_price(value: str | None) -> float | None:
        """
        Parses a price string from the Nasdaq API, stripping $ and commas.
        """
        if not value or value == "N/A":
            return None
        return float(value.replace("$", "").replace(",", ""))

    @staticmethod
    def get_avg_price(ticker: str, date_obj: date, **kwargs) -> float | None:
        """
        Gets the average daily price for a ticker on a specific date from the Nasdaq API.
        Falls back to close price for assets without high/low data (e.g., mutual funds).
        """
        row = Nasdaq._fetch_historical(ticker, date_obj)
        if not row:
            return None

        high = Nasdaq._parse_price(row.get("high"))
        low = Nasdaq._parse_price(row.get("low"))

        if high is not None and low is not None and high != low:
            return round((high + low) / 2, 2)

        # Mutual funds report the same value for open/high/low/close (NAV)
        close = Nasdaq._parse_price(row.get("close"))
        return round(close, 2) if close is not None else None

    @staticmethod
    def get_current_price(ticker: str, **kwargs) -> float | None:
        """
        Gets the most recent available price from the Nasdaq API.
        Uses a 5-day window to find the latest trading day.
        """
        today = date.today()
        for row in Nasdaq._historical_rows(ticker, today - timedelta(days=5), today, limit=1):
            close = Nasdaq._parse_price(row.get("close"))
            if close is not None:
                return round(close, 2)
        return None
