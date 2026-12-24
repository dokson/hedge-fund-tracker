from collections.abc import Callable
from datetime import date

from yfinance.exceptions import YFRateLimitError

from app.stocks.libraries import Nasdaq, PriceProvider, StockAnalysis, TradingView, YFinance
from app.stocks.libraries.yfinance import ExitQuote
from app.stocks.lookup_status import note_provider_failure
from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)


def _first_price_result[T](
    ticker: str, operation: str, lookup: Callable[[type[PriceProvider]], T | None]
) -> T | None:
    """
    Return the first answer, counting failed requests separately from ordinary misses.
    """
    for provider in PriceFetcher.get_libraries():
        try:
            result = lookup(provider)
            if result is not None:
                return result
        except Exception as exc:
            note_provider_failure(provider.__name__, rate_limited=isinstance(exc, YFRateLimitError))
            logger.error(
                "%s failed to get %s for %s",
                provider.__name__,
                operation,
                log_safe(ticker),
                exc_info=True,
            )
    return None


class PriceFetcher:
    """
    Orchestrates the retrieval of stock prices using multiple libraries as fallbacks.
    """

    @staticmethod
    def get_libraries() -> list[type[PriceProvider]]:
        """
        Returns the price providers in lookup order.
        """
        return [YFinance, TradingView, Nasdaq, StockAnalysis]

    @staticmethod
    def get_current_price(ticker: str) -> float | None:
        """
        Gets the current price for a ticker by querying libraries in order.
        """
        price = _first_price_result(ticker, "price", lambda p: p.get_current_price(ticker))
        if price is None:
            logger.error(
                "PriceFetcher: Failed to get current price for %s from all sources.",
                log_safe(ticker),
                exc_info=True,
            )
        return price

    @staticmethod
    def get_history(ticker: str, period: str = "5y") -> list[dict]:
        """
        Gets monthly close-price history for a ticker by querying libraries in order.

        Returns the first non-empty list of {"date", "close"} points produced by any library,
        or an empty list if every source fails.
        """
        points = _first_price_result(
            ticker, "history", lambda p: p.get_history(ticker, period) or None
        )
        if points is None:
            logger.error(
                "PriceFetcher: Failed to get history for %s from all sources.",
                log_safe(ticker),
                exc_info=True,
            )
            return []
        return points

    @staticmethod
    def get_avg_price(
        ticker: str, date_obj: date, *, exit_quote: ExitQuote | None = None
    ) -> float | None:
        """
        Gets the average price for a ticker on a specific date by querying libraries in order.
        """

        def lookup(provider: type[PriceProvider]) -> float | None:
            """
            Only Yahoo can supply an exit quote in the same request.
            """
            if provider is YFinance and exit_quote is not None:
                return YFinance.get_avg_price(ticker, date_obj, exit_quote=exit_quote)
            return provider.get_avg_price(ticker, date_obj)

        price = _first_price_result(ticker, "avg price", lookup)
        if price is None:
            logger.error(
                "PriceFetcher: Failed to get avg price for %s on %s from all sources.",
                log_safe(ticker),
                date_obj,
            )
        return price

    @staticmethod
    def get_last_price_in_range(ticker: str, start: date, end: date) -> float | None:
        """
        Gets the price of the last bar in (start, end] for a ticker by querying libraries in order.
        """
        price = _first_price_result(
            ticker, "last price in range", lambda p: p.get_last_price_in_range(ticker, start, end)
        )
        if price is None:
            logger.warning(
                "PriceFetcher: No bar for %s between %s and %s from any source.",
                log_safe(ticker),
                start,
                end,
            )
        return price
