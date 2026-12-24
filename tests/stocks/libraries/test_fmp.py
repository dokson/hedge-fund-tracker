import unittest
from unittest.mock import patch

from app.stocks.libraries.fmp import FMP
from tests.stocks.libraries import mock_response


class TestFmpGetCusip(unittest.TestCase):
    @patch("app.stocks.libraries.fmp.requests.get")
    def test_returns_cusip_for_us_ticker(self, mock_get):
        """
        Returns the CUSIP from the profile payload for a US-listed equity.
        """
        mock_get.return_value = mock_response(
            200,
            [{"symbol": "AAPL", "cusip": "037833100", "isin": "US0378331005"}],
        )

        with patch.object(FMP, "API_KEY", "test-key"):
            self.assertEqual(FMP.get_cusip("AAPL"), "037833100")

        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["symbol"], "AAPL")
        self.assertEqual(params["apikey"], "test-key")

    @patch("app.stocks.libraries.fmp.requests.get")
    @patch.object(FMP, "API_KEY", "test-key")
    def test_no_cusip_for_foreign_missing_or_rate_limited_profiles(self, mock_get):
        """
        A foreign ISIN is not a CUSIP, and neither an empty profile nor a
        rate-limit response supplies one.
        """
        cases = (
            ("QTEX", 200, [{"symbol": "QTEX", "cusip": None, "isin": "IL0011715781"}]),
            ("ZZZZ", 200, []),
            ("AAPL", 429, {"Error Message": "rate limit"}),
        )
        for ticker, status, payload in cases:
            with self.subTest(ticker=ticker, status=status):
                mock_get.return_value = mock_response(status, payload)
                self.assertIsNone(FMP.get_cusip(ticker))

    @patch("app.stocks.libraries.fmp.requests.get")
    def test_returns_none_without_api_key(self, mock_get):
        """
        Returns None and skips the HTTP call when FMP_API_KEY is unset.
        """
        with patch.object(FMP, "API_KEY", None):
            self.assertIsNone(FMP.get_cusip("AAPL"))
        mock_get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
