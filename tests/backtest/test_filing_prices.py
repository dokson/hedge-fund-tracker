"""
Filing-implied prices: a quarter's own 13F market value per share, the price of
last resort for a name the providers no longer serve.
"""

import unittest

import pandas as pd

from app.backtest.filing_prices import implied_prices, latest_filing_price

_STOCKS = pd.DataFrame(
    {"Ticker": ["AAA", "AAA", "BBB", "CCC"]},
    index=pd.Index(["000000101", "000000202", "000000303", "000000404"], name="CUSIP"),
)


class ImpliedPricesTest(unittest.TestCase):
    """
    implied_prices turns quarter rows into a ticker -> price-per-share map.
    """

    def test_sums_equity_holdings_across_funds_and_cusips(self):
        """
        Value over shares is computed on every equity row of the ticker, across funds and CUSIPs.
        """
        quarter = pd.DataFrame(
            {
                "CUSIP": ["000000101", "000000101", "000000202"],
                "Shares": ["100", "300", "100"],
                "Value": ["10K", "30K", "10K"],
            }
        )
        self.assertEqual(implied_prices(quarter, _STOCKS), {"AAA": 100.0})

    def test_ignores_debt_rows_zero_shares_and_unknown_cusips(self):
        """
        A debt CUSIP, a zero-share row and a CUSIP missing from stocks never set a price.
        """
        quarter = pd.DataFrame(
            {
                "CUSIP": ["000000303", "000000AB3", "000000404", "999999901"],
                "Shares": ["10", "1000000", "0", "5"],
                "Value": ["1K", "1M", "5K", "5K"],
            }
        )
        self.assertEqual(implied_prices(quarter, _STOCKS), {"BBB": 100.0})


class LatestFilingPriceTest(unittest.TestCase):
    """
    latest_filing_price walks back to the last quarter that still priced the name.
    """

    PRICES = {"2025Q1": {"AAA": 10.0, "BBB": 7.0}, "2025Q2": {"AAA": 12.0}, "2025Q3": {}}
    QUARTERS = ["2025Q1", "2025Q2", "2025Q3"]

    def test_uses_the_most_recent_price_at_or_before_the_screen_quarter(self):
        for ticker, quarter, expected in (
            ("AAA", "2025Q2", 12.0),
            ("AAA", "2025Q3", 12.0),
            ("BBB", "2025Q3", 7.0),
            ("AAA", "2024Q4", None),
            ("ZZZ", "2025Q3", None),
        ):
            with self.subTest(ticker=ticker, quarter=quarter):
                price = latest_filing_price(ticker, quarter, self.QUARTERS, self.PRICES.__getitem__)
                if expected is None:
                    self.assertIsNone(price)
                else:
                    self.assertEqual(price, expected)


if __name__ == "__main__":
    unittest.main()
