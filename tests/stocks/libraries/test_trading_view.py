import unittest
from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd

from app.stocks.libraries.trading_view import TradingView


def _make_hist_df(close=152.5, high=155.0, low=145.0, date_str="2023-12-25"):
    """
    Creates a minimal DataFrame mimicking tvDatafeed output.
    """
    return pd.DataFrame(
        {"close": [close], "high": [high], "low": [low]}, index=pd.to_datetime([date_str])
    )


class TestTradingViewGetCurrentPrice(unittest.TestCase):
    @patch("app.stocks.libraries.trading_view.TvDatafeed")
    def test_returns_price_from_first_successful_exchange(self, mock_tv_class):
        """
        Returns the last close price from the first exchange that returns data.
        """
        mock_tv_class.return_value.get_hist.return_value = _make_hist_df(close=152.5)

        price = TradingView.get_current_price("AAPL")

        self.assertEqual(price, 152.5)
        self.assertIsInstance(price, float)

    @patch("app.stocks.libraries.trading_view.TvDatafeed")
    def test_falls_back_when_first_exchange_has_no_price(self, mock_tv_class):
        for failure in (None, Exception("Exchange unavailable")):
            with self.subTest(failure=failure):

                def get_hist(*, exchange, failure=failure, **kwargs):
                    if exchange != TradingView.EXCHANGES[0]:
                        return _make_hist_df(close=149.99)
                    if failure is not None:
                        raise failure
                    return None

                mock_tv_class.return_value.get_hist.side_effect = get_hist
                self.assertEqual(TradingView.get_current_price("AAPL"), 149.99)

    @patch("app.stocks.libraries.trading_view.TvDatafeed")
    def test_returns_none_when_no_exchange_has_data(self, mock_tv_class):
        """
        Returns None (not an exception) when every exchange returns None, an
        empty DataFrame, or raises.
        """
        get_hist = mock_tv_class.return_value.get_hist
        for label, configure in (
            ("none", lambda: setattr(get_hist, "return_value", None)),
            ("empty", lambda: setattr(get_hist, "return_value", pd.DataFrame())),
            ("raises", lambda: setattr(get_hist, "side_effect", Exception("Network error"))),
        ):
            with self.subTest(case=label):
                configure()

                self.assertIsNone(TradingView.get_current_price("AAPL"))


class TestTradingViewGetAvgPrice(unittest.TestCase):
    @patch("app.stocks.libraries.trading_view.TvDatafeed")
    def test_averages_the_latest_bar_at_or_before_the_requested_date(self, mock_tv_class):
        exact = _make_hist_df(high=160.0, low=140.0, date_str="2023-12-25")
        surrounding = pd.DataFrame(
            {"close": [10.0, 20.0, 30.0], "high": [12.0, 22.0, 32.0], "low": [8.0, 18.0, 28.0]},
            index=pd.to_datetime(["2023-12-20", "2023-12-22", "2023-12-27"]),
        )
        for name, first, fallback, expected in (
            ("exact date", exact, exact, 150.0),
            ("prior trading day", surrounding, surrounding, 20.0),
            ("second exchange", None, exact, 150.0),
        ):
            with self.subTest(name):

                def get_hist(*, exchange, first=first, fallback=fallback, **kwargs):
                    return first if exchange == TradingView.EXCHANGES[0] else fallback

                mock_tv_class.return_value.get_hist.side_effect = get_hist
                self.assertEqual(TradingView.get_avg_price("AAPL", date(2023, 12, 25)), expected)

    @patch("app.stocks.libraries.trading_view.TvDatafeed")
    def test_no_average_without_an_eligible_bar(self, mock_tv_class):
        for name, data in (
            ("future bars only", _make_hist_df(date_str="2023-12-27")),
            ("no data", None),
        ):
            with self.subTest(name):
                mock_tv_class.return_value.get_hist.return_value = data
                self.assertIsNone(TradingView.get_avg_price("AAPL", date(2023, 12, 25)))


def _symbol_search_response(symbols):
    """
    Builds a mock requests.Response for the TradingView symbol_search endpoint.
    """
    resp = MagicMock()
    resp.ok = True
    resp.status_code = 200
    resp.json.return_value = {"symbols": symbols}
    return resp


class TestTradingViewIdentifierLookup(unittest.TestCase):
    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_ticker_returns_first_us_exchange_match(self, mock_get):
        """
        Converts CUSIP to ISIN, calls symbol_search, returns the ticker of the first US-listed match.
        """
        mock_get.return_value = _symbol_search_response(
            [
                {
                    "symbol": "1AAPL",
                    "description": "Apple Inc.",
                    "exchange": "MIL",
                    "type": "stock",
                },
                {
                    "symbol": "AAPL",
                    "description": "Apple Inc.",
                    "exchange": "NASDAQ",
                    "type": "stock",
                },
            ]
        )

        ticker = TradingView.get_ticker("037833100")

        self.assertEqual(ticker, "AAPL")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["text"], "US0378331005")

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_ticker_returns_none_when_only_non_us_listings(self, mock_get):
        """
        Returns None when the ISIN search yields only non-US listings — picking a
        German/EU listing as if it were the US ticker would silently corrupt
        stocks.csv (real-world incident: Chronoscale ISIN matched only GETTEX).
        """
        mock_get.return_value = _symbol_search_response(
            [
                {
                    "symbol": "23E0",
                    "description": "CHRONOSCALE",
                    "exchange": "GETTEX",
                    "type": "stock",
                }
            ]
        )

        self.assertIsNone(TradingView.get_ticker("282644400"))

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_ticker_falls_back_to_non_us_description_when_isin_has_no_us_match(self, mock_get):
        """
        When the ISIN search returns only non-US listings, retries the search using
        the description of the first non-US match as the query — that description
        carries the *current* company name (which beats a possibly-stale name from
        the SEC 13F: e.g. Ekso Bionics was renamed to ChronoScale, but BlackRock's
        13F still lists 'EKSO BIONICS HLDGS INC').
        """
        # First call (ISIN): only non-US listings carrying the CURRENT company name.
        # Second call (description-based name search): NASDAQ match.
        mock_get.side_effect = [
            _symbol_search_response(
                [{"symbol": "23E0", "description": "CHRONOSCALE CORPORATION", "exchange": "GETTEX"}]
            ),
            _symbol_search_response(
                [
                    {
                        "symbol": "CHRN",
                        "description": "ChronoScale Corporation",
                        "exchange": "NASDAQ",
                    },
                    {"symbol": "0IFR", "description": "ChronoScale Corporation", "exchange": "LSE"},
                ]
            ),
        ]

        ticker = TradingView.get_ticker("282644400", company_name="EKSO BIONICS HLDGS INC")

        self.assertEqual(ticker, "CHRN")
        # The second call must query using the TV-provided description, NOT the
        # stale 13F company_name, to handle company renames correctly.
        second_call_params = mock_get.call_args_list[1].kwargs["params"]
        self.assertEqual(second_call_params["text"], "CHRONOSCALE CORPORATION")

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_strips_em_highlight_tags_from_results(self, mock_get):
        """
        TradingView wraps the matched substring with <em>...</em> tags in the
        description (and sometimes the symbol). Those tags must be stripped before
        the data lands in stocks.csv.
        """
        mock_get.return_value = _symbol_search_response(
            [
                {
                    "symbol": "CHRN",
                    "description": "<em>ChronoScale</em> <em>Corporation</em>",
                    "exchange": "NASDAQ",
                }
            ]
        )

        self.assertEqual(TradingView.get_company("282644301"), "ChronoScale Corporation")
        self.assertEqual(TradingView.get_ticker("282644301"), "CHRN")

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_ticker_skips_description_fallback_when_no_isin_results(self, mock_get):
        """
        When the ISIN search itself returns nothing, there is no description to fall
        back on — returns None without a second HTTP call.
        """
        mock_get.return_value = _symbol_search_response([])

        self.assertIsNone(TradingView.get_ticker("282644400"))
        self.assertEqual(mock_get.call_count, 1)

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_ticker_returns_none_on_invalid_cusip(self, mock_get):
        """
        Returns None when the CUSIP cannot be converted to an ISIN (skips the HTTP call).
        """
        self.assertIsNone(TradingView.get_ticker("BADCUSIP"))
        mock_get.assert_not_called()

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_ticker_returns_none_on_http_error(self, mock_get):
        """
        Returns None when the endpoint replies with a non-OK status.
        """
        resp = MagicMock()
        resp.ok = False
        resp.status_code = 403
        mock_get.return_value = resp

        self.assertIsNone(TradingView.get_ticker("037833100"))

    @patch("app.stocks.libraries.trading_view.browser_get")
    def test_get_company_returns_formatted_description(self, mock_get):
        """
        Returns the description of the best match, run through format_string.
        """
        mock_get.return_value = _symbol_search_response(
            [
                {
                    "symbol": "AAPL",
                    "description": "APPLE INC",
                    "exchange": "NASDAQ",
                    "type": "stock",
                }
            ]
        )

        self.assertEqual(TradingView.get_company("037833100"), "Apple Inc")


if __name__ == "__main__":
    unittest.main()
