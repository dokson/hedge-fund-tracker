"""
This package contains the various financial data library clients.

By importing the classes here, we can simplify imports in other parts of the application,
allowing `from app.stocks.libraries import YFinance, OpenFIGI`, etc.
"""

from app.stocks.libraries.base_library import IdentityProvider, PriceProvider
from app.stocks.libraries.fmp import FMP
from app.stocks.libraries.nasdaq import Nasdaq
from app.stocks.libraries.openfigi import OpenFIGI
from app.stocks.libraries.stockanalysis import StockAnalysis
from app.stocks.libraries.trading_view import TradingView
from app.stocks.libraries.yfinance import YFinance

# Defines the public API of this package
__all__ = [
    "FMP",
    "IdentityProvider",
    "Nasdaq",
    "OpenFIGI",
    "PriceProvider",
    "StockAnalysis",
    "TradingView",
    "YFinance",
]
