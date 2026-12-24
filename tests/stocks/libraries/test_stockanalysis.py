import json
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from app.stocks.libraries.stockanalysis import StockAnalysis
from app.utils.metrics import PRICE_LOOKUP_FAILURES


def _make_api_response(rows):
    """
    Creates a mock StockAnalysis API JSON response with the given rows.
    """
    return {"status": 200, "data": rows}


class TestStockAnalysisFetchHistory(unittest.TestCase):
    @patch("app.stocks.libraries.stockanalysis.browser_get")
    def test_json_rate_limits_and_server_errors_are_not_unknown_symbols(self, mock_get):
        """
        A temporary error in either status must not settle an old price gap.
        """
        from app.stocks.lookup_status import tracking

        for status, code in ((429, 400), (503, 400), (200, 429), (200, 503)):
            with self.subTest(status=status, code=code), tracking() as lookup:
                mock_get.return_value.status_code = status
                mock_get.return_value.json.return_value = {"status": code, "data": None}
                self.assertIsNone(StockAnalysis.get_avg_price("AAA", date(2025, 3, 31)))
                self.assertTrue(lookup.failed)

    @patch("app.stocks.libraries.stockanalysis.browser_get")
    def test_returns_rows_from_api(self, mock_get):
        """
        Returns the raw rows list from a successful API response.
        """
        mock_resp = MagicMock()
        mock_resp.json.return_value = _make_api_response(
            [{"t": "2025-07-16", "o": 392.53, "h": 395.0, "l": 374.3, "c": 374.3}]
        )
        mock_get.return_value = mock_resp

        rows = StockAnalysis._fetch_history("ANSS", "5Y", "Daily")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["c"], 374.3)

    @patch("app.stocks.libraries.stockanalysis.browser_get")
    def test_empty_history_for_unknown_symbol_or_failed_request(self, mock_get):
        mock_get.return_value.json.return_value = {"status": 404, "data": None}
        for ticker, error in (("UNKNOWN", None), ("ANSS", Exception("Network error"))):
            with self.subTest(ticker=ticker):
                mock_get.side_effect = error
                self.assertEqual(StockAnalysis._fetch_history(ticker, "5Y", "Daily"), [])

    @patch("app.stocks.libraries.stockanalysis.browser_get")
    def test_non_json_body_is_a_quiet_miss(self, mock_get):
        """
        A non-JSON page (a delisted or unknown symbol) is no data: one line, no traceback.
        """
        mock_resp = MagicMock()
        mock_resp.json.side_effect = json.JSONDecodeError("Expecting value", "<html>", 0)
        mock_get.return_value = mock_resp

        mock_resp.status_code = 404
        failures = PRICE_LOOKUP_FAILURES.labels(provider="StockAnalysis")
        before = failures._value.get()

        with self.assertLogs("app.stocks.libraries.stockanalysis", level="WARNING") as logs:
            rows = StockAnalysis._fetch_history("CADE", "5Y", "Daily")

        self.assertEqual(rows, [])
        self.assertEqual(len(logs.records), 1)
        self.assertIsNone(logs.records[0].exc_info)
        self.assertIn("CADE", logs.records[0].getMessage())
        self.assertIn("404", logs.records[0].getMessage())
        self.assertEqual(failures._value.get(), before + 1)

    @patch("app.stocks.libraries.stockanalysis.browser_get")
    def test_an_unknown_us_symbol_is_looked_up_on_the_otc_listing(self, mock_get):
        """
        Names moved to OTC (a bankruptcy, a foreign issuer's ADR) live under another
        path: a US listing with no data falls back to it.
        """
        unknown = MagicMock(status_code=400)
        unknown.json.return_value = {"status": 400, "message": "Unknown error"}
        otc = MagicMock(status_code=200)
        otc.json.return_value = _make_api_response([{"t": "2026-05-26", "h": 0.014, "l": 0.012}])
        mock_get.side_effect = [unknown, otc]

        rows = StockAnalysis._fetch_history("TSEOF", "5Y", "Daily")

        self.assertEqual(rows, [{"t": "2026-05-26", "h": 0.014, "l": 0.012}])
        urls = [call.args[0] for call in mock_get.call_args_list]
        self.assertIn("/s/TSEOF/history", urls[0])
        self.assertIn("/a/otc-TSEOF/history", urls[1])

    @patch("app.stocks.libraries.stockanalysis.browser_get")
    def test_every_unanswered_lookup_marks_a_provider_failure(self, mock_get):
        """
        Blocked, unreadable or failed requests leave the lookup unanswered; an
        unknown symbol answered with no data does not.
        """
        from curl_cffi.requests.exceptions import Timeout

        from app.stocks.lookup_status import tracking

        self.addCleanup(setattr, StockAnalysis, "_blocked", False)
        blocked = MagicMock(status_code=403)
        unreadable = MagicMock(status_code=502)
        unreadable.json.side_effect = json.JSONDecodeError("Expecting value", "<html>", 0)
        unknown = MagicMock(status_code=400)
        unknown.json.return_value = {"status": 400, "message": "Unknown error"}
        cases = (
            ("timeout", [Timeout("t")] * 3, True),
            ("unreadable", [unreadable], True),
            ("unknown on both listings", [unknown, unknown], False),
            ("403", [blocked], True),
            ("skipped after 403", [], True),
        )
        for name, responses, failed in cases:
            with self.subTest(name), patch("tenacity.nap.time.sleep"):
                mock_get.side_effect = responses
                with tracking() as status, patch("app.stocks.libraries.stockanalysis.logger"):
                    StockAnalysis.get_avg_price("OLO", date(2025, 9, 30))
                self.assertEqual(status.failed, failed)


class TestStockAnalysisGetAvgPrice(unittest.TestCase):
    @patch("app.stocks.libraries.stockanalysis.StockAnalysis._fetch_history")
    def test_averages_the_last_bar_at_or_before_the_requested_date(self, mock_fetch):
        """
        Delisted tickers such as ANSS still have historical bars. Use an exact
        match when possible and the last trading day for a weekend or holiday.
        """
        bars = [
            {"t": "2025-05-15", "o": 347.43, "h": 349.1, "l": 342.45, "c": 343.52},
            {"t": "2025-05-14", "o": 345.15, "h": 350.7, "l": 345.15, "c": 347.87},
            {"t": "2025-05-13", "o": 344.62, "h": 348.91, "l": 344.62, "c": 347.08},
        ]
        for day, rows, expected in (
            (15, bars[:2], round((349.1 + 342.45) / 2, 2)),
            (16, bars[1:], round((350.7 + 345.15) / 2, 2)),
        ):
            with self.subTest(day=day):
                mock_fetch.return_value = rows
                self.assertEqual(StockAnalysis.get_avg_price("ANSS", date(2025, 5, day)), expected)

    @patch("app.stocks.libraries.stockanalysis.StockAnalysis._fetch_history")
    def test_returns_none_when_no_bar_at_or_before_date(self, mock_fetch):
        """
        Returns None when every row is after the requested date.
        """
        mock_fetch.return_value = [{"t": "2025-05-14", "o": 1, "h": 1, "l": 1, "c": 1}]

        price = StockAnalysis.get_avg_price("ANSS", date(2025, 1, 1))

        self.assertIsNone(price)
        mock_fetch.return_value = []
        self.assertIsNone(StockAnalysis.get_avg_price("UNKNOWN", date(2025, 5, 15)))


class TestStockAnalysisGetCurrentPrice(unittest.TestCase):
    @patch("app.stocks.libraries.stockanalysis.StockAnalysis._fetch_history")
    def test_returns_close_of_most_recent_row(self, mock_fetch):
        """
        Returns the close price of the most recent bar (rows are newest-first).
        """
        mock_fetch.return_value = [
            {"t": "2026-07-28", "o": 340.03, "h": 342.89, "l": 335.6, "c": 340.08},
            {"t": "2026-07-27", "o": 334.54, "h": 339.57, "l": 334.02, "c": 336.91},
        ]

        price = StockAnalysis.get_current_price("AAPL")

        self.assertEqual(price, 340.08)

    @patch("app.stocks.libraries.stockanalysis.StockAnalysis._fetch_history")
    def test_returns_none_when_no_rows(self, mock_fetch):
        """
        Returns None when the API has no data.
        """
        mock_fetch.return_value = []

        price = StockAnalysis.get_current_price("UNKNOWN")

        self.assertIsNone(price)


class TestStockAnalysisGetHistory(unittest.TestCase):
    @patch("app.stocks.libraries.stockanalysis.StockAnalysis._fetch_history")
    def test_returns_points_oldest_first(self, mock_fetch):
        """
        Reverses the API's newest-first rows into oldest-first {date, open, high, low, close} points.
        """
        mock_fetch.return_value = [
            {"t": "2025-05-15", "o": 347.43, "h": 349.1, "l": 342.45, "c": 343.52},
            {"t": "2025-05-14", "o": 345.15, "h": 350.7, "l": 345.15, "c": 347.87},
        ]

        points = StockAnalysis.get_history("ANSS", period="5y")

        assert points is not None
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0]["date"], "2025-05-14")
        self.assertEqual(points[1]["date"], "2025-05-15")
        self.assertEqual(points[0]["close"], 347.87)

    @patch("app.stocks.libraries.stockanalysis.StockAnalysis._fetch_history")
    def test_returns_none_when_no_rows(self, mock_fetch):
        """
        Returns None when the API has no data, matching the FinanceLibrary contract.
        """
        mock_fetch.return_value = []

        points = StockAnalysis.get_history("UNKNOWN")

        self.assertIsNone(points)


if __name__ == "__main__":
    unittest.main()
