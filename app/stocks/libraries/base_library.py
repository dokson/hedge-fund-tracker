from abc import ABC, abstractmethod
from datetime import date


class IdentityProvider(ABC):
    """
    Resolves CUSIPs to tickers and company names.
    """

    @staticmethod
    @abstractmethod
    def get_ticker(cusip: str, **kwargs) -> str | None:
        """
        Gets the ticker for a given CUSIP.
        """
        pass

    @staticmethod
    @abstractmethod
    def get_company(cusip: str, **kwargs) -> str | None:
        """
        Gets the company name for a given CUSIP.
        """
        pass


class PriceProvider(ABC):
    """
    Provides current and daily prices, optionally range quotes and history.
    """

    @staticmethod
    @abstractmethod
    def get_current_price(ticker: str) -> float | None:
        """
        Gets the current price for a ticker.
        """
        pass

    @staticmethod
    @abstractmethod
    def get_avg_price(ticker: str, date_obj: date) -> float | None:
        """
        Gets the average price for a ticker on a specific date.
        """
        pass

    @staticmethod
    def get_last_price_in_range(ticker: str, start: date, end: date, **kwargs) -> float | None:
        """
        Gets the price of the last bar in (start, end] for a ticker. Default no-op.
        """
        return None

    @staticmethod
    def get_history(ticker: str, period: str = "5y", **kwargs) -> list[dict] | None:
        """
        Gets historical price points for a ticker. Default no-op.
        """
        return None
