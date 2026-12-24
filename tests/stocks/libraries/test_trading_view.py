import unittest
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from app.stocks.libraries.trading_view import TradingView
from app.stocks.libraries.tradingview_ws import Bar
from app.stocks.lookup_status import tracking


def _bar(day, open_=10.0, high=12.0, low=8.0, close=11.0):
    """
    Builds a price bar for an ISO date.
    """
    return Bar(date.fromisoformat(day), open_, high, low, close)


@patch("app.stocks.libraries.trading_view.fetch_bars")
class TestTradingViewPrices(unittest.TestCase):
    def test_current_price_is_the_last_close(self, mock_bars):
        """
        The newest of the two bars wins; an unlisted symbol has no price.
        """
        for bars, expected in (
            ([_bar("2026-12-18", close=1.98), _bar("2026-12-21", close=2.0)], 2.0),
            ([], None),
        ):
            with self.subTest(expected=expected):
                mock_bars.return_value = bars
                self.assertEqual(TradingView.get_current_price("PYYX"), expected)

    def test_averages_the_latest_bar_at_or_before_the_requested_date(self, mock_bars):
        """
        A holiday resolves to the trading day before it, never to a later one.
        """
        friday, wednesday = _bar("2023-12-22", high=22.0, low=18.0), _bar("2023-12-27")
        for name, bars, expected in (
            ("exact date", [friday, _bar("2023-12-25", high=160.0, low=140.0)], 150.0),
            ("prior trading day", [friday, wednesday], 20.0),
            ("future bars only", [wednesday], None),
            ("no data", [], None),
        ):
            with self.subTest(name):
                mock_bars.return_value = bars
                self.assertEqual(TradingView.get_avg_price("AAPL", date(2023, 12, 25)), expected)

    def test_old_date_uses_deeper_history_and_an_older_one_is_a_final_miss(self, mock_bars):
        """
        A lookup can reach beyond a quarter; before the first trading day there is no price, and
        asking again on every run would not find one.
        """
        today = date(2026, 6, 30)
        bars = [Bar(today - timedelta(days=i), 10, 12, 8, 11) for i in reversed(range(301))]
        with patch("app.stocks.libraries.trading_view.date") as clock:
            clock.today.return_value = today
            mock_bars.side_effect = lambda _ticker, _interval, count, _exchanges: bars[-count:]
            with self.subTest("available"):
                self.assertEqual(TradingView.get_avg_price("AAA", bars[0].day), 10)
            with self.subTest("not listed yet"), tracking() as lookup:
                self.assertIsNone(TradingView.get_avg_price("AAA", date(2024, 1, 1)))
                self.assertFalse(lookup.failed)

    def test_year_to_date_history_leaves_out_last_year(self, mock_bars):
        """
        The bars fetched for the year to date reach into the previous one.
        """
        year = date.today().year
        mock_bars.return_value = [_bar(f"{year - 1}-12-31"), _bar(f"{year}-01-01", open_=1.23456)]

        history = TradingView.get_history("AAPL", "ytd")

        self.assertEqual(
            history,
            [{"date": f"{year}-01-01", "open": 1.2346, "high": 12.0, "low": 8.0, "close": 11.0}],
        )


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
