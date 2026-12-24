import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from app.stocks.libraries.nasdaq import Nasdaq
from app.stocks.lookup_status import tracking


def _make_api_response(rows, total_records=None):
    """
    Creates a mock Nasdaq API JSON response with the given rows.
    """
    if total_records is None:
        total_records = len(rows)
    return {
        "data": {
            "symbol": "TEST",
            "totalRecords": total_records,
            "tradesTable": {
                "headers": {},
                "rows": rows,
            },
        },
        "status": {"rCode": 200},
    }


def _make_empty_response():
    """
    Creates a mock Nasdaq API response with no data.
    """
    return {"data": None, "status": {"rCode": 400}}


class TestNasdaqParsePrice(unittest.TestCase):
    def test_parses_numbers_with_or_without_currency_formatting(self):
        """
        Parses plain numbers and strips the $ prefix and comma separators.
        """
        for raw, expected in (("10.23", 10.23), ("$1,234.56", 1234.56)):
            with self.subTest(raw=raw):
                self.assertEqual(Nasdaq._parse_price(raw), expected)

    def test_returns_none_for_missing_values(self):
        """
        Returns None for N/A, empty and None inputs.
        """
        for raw in ("N/A", "", None):
            with self.subTest(raw=raw):
                self.assertIsNone(Nasdaq._parse_price(raw))


class TestNasdaqFetchHistorical(unittest.TestCase):
    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_unanswered_history_is_not_a_settled_miss(self, mock_get):
        """
        An HTTP failure, JSON error status or block page is not an unknown symbol.
        """
        for status, code, error, failed in (
            (429, 400, None, True),
            (503, 400, None, True),
            (200, 503, None, True),
            (200, 200, ValueError("block page"), True),
            (200, 400, None, False),
        ):
            with self.subTest(status=status, code=code), tracking() as lookup:
                mock_get.return_value.status_code = status
                mock_get.return_value.json.side_effect = error
                mock_get.return_value.json.return_value = {"data": None, "status": {"rCode": code}}
                self.assertIsNone(Nasdaq.get_avg_price("AAA", date(2025, 3, 31)))
                self.assertEqual(lookup.failed, failed)

    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_returns_matching_row_for_date(self, mock_get):
        """
        Returns the row matching the requested date.
        """
        mock_resp = MagicMock()
        mock_resp.json.return_value = _make_api_response(
            [
                {"date": "03/28/2026", "close": "10.50", "high": "10.50", "low": "10.50"},
                {"date": "03/27/2026", "close": "10.23", "high": "10.23", "low": "10.23"},
            ]
        )
        mock_get.return_value = mock_resp

        row = Nasdaq._fetch_historical("FMSMX", date(2026, 3, 27))

        self.assertEqual(row["close"], "10.23")

    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_no_historical_row_without_an_exact_match(self, mock_get):
        other_day = _make_api_response(
            [{"date": "03/28/2026", "close": "10.50", "high": "10.50", "low": "10.50"}]
        )
        cases = (
            ("wrong day", "FMSMX", other_day, None),
            ("no data", "UNKNOWN", _make_empty_response(), None),
            ("request failed", "FMSMX", None, Exception("Network error")),
        )
        for name, ticker, payload, error in cases:
            with self.subTest(name):
                mock_get.return_value.json.return_value = payload
                mock_get.side_effect = error
                self.assertIsNone(Nasdaq._fetch_historical(ticker, date(2026, 3, 27)))


class TestNasdaqGetAvgPrice(unittest.TestCase):
    @patch("app.stocks.libraries.nasdaq.Nasdaq._fetch_historical")
    def test_daily_average_or_mutual_fund_nav(self, mock_fetch):
        """
        Use the high/low midpoint for stocks and the closing NAV for funds.
        Missing rows or unavailable prices leave the day unpriced.
        """
        cases = (
            ("FMSMX", {"close": "10.23", "high": "10.23", "low": "10.23"}, 10.23),
            ("AAPL", {"close": "$248.80", "high": "$255.49", "low": "$248.07"}, 251.78),
            ("UNKNOWN", None, None),
            ("UNKNOWN", {"close": "N/A", "high": "N/A", "low": "N/A"}, None),
        )
        for ticker, row, expected in cases:
            with self.subTest(ticker=ticker, row=row):
                mock_fetch.return_value = None if row is None else {"date": "03/27/2026", **row}
                price = Nasdaq.get_avg_price(ticker, date(2026, 3, 27))
                if expected is None:
                    self.assertIsNone(price)
                else:
                    self.assertEqual(price, expected)


class TestNasdaqGetCurrentPrice(unittest.TestCase):
    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_returns_latest_close_price(self, mock_get):
        """
        Returns the close price from the most recent row.
        """
        mock_resp = MagicMock()
        mock_resp.json.return_value = _make_api_response(
            [
                {"date": "03/31/2026", "close": "10.22"},
            ]
        )
        mock_get.return_value = mock_resp

        price = Nasdaq.get_current_price("FMSMX")

        self.assertEqual(price, 10.22)

    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_returns_none_when_no_data(self, mock_get):
        """
        Returns None when the API returns no data.
        """
        mock_resp = MagicMock()
        mock_resp.json.return_value = _make_empty_response()
        mock_get.return_value = mock_resp

        price = Nasdaq.get_current_price("UNKNOWN")

        self.assertIsNone(price)


class TestNasdaqGetSymbolChanges(unittest.TestCase):
    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_returns_list_of_old_new_ticker_pairs(self, mock_get):
        """
        Returns a list of dicts with oldSymbol, newSymbol, and companyName.
        """
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "data": {
                "symbolChangeHistoryTable": {
                    "rows": [
                        {
                            "oldSymbol": "BITF",
                            "newSymbol": "KEEL",
                            "companyName": "Keel Infrastructure Corp.",
                        },
                        {
                            "oldSymbol": "NBY",
                            "newSymbol": "SDEV",
                            "companyName": "Stablecoin Development Corp.",
                        },
                    ]
                }
            }
        }
        mock_get.return_value = mock_resp

        changes = Nasdaq.get_symbol_changes()

        self.assertEqual(len(changes), 2)
        self.assertEqual(changes[0]["oldSymbol"], "BITF")
        self.assertEqual(changes[0]["newSymbol"], "KEEL")
        self.assertEqual(changes[1]["oldSymbol"], "NBY")

    @patch("app.stocks.libraries.nasdaq.browser_get")
    def test_empty_symbol_changes_when_feed_is_empty_or_unavailable(self, mock_get):
        mock_get.return_value.json.return_value = {"data": None}
        for error in (None, Exception("Network error")):
            with self.subTest(error=error):
                mock_get.side_effect = error
                self.assertEqual(Nasdaq.get_symbol_changes(), [])


if __name__ == "__main__":
    unittest.main()
