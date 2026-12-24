import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.backtest.price_cache import PriceCache, forget_prices


def RECENT() -> date:
    """
    A "today" one day after the 2025-05-15 lookups, so their misses can still resolve.
    """
    return date(2025, 5, 16)


def LATER() -> date:
    """
    A "today" long after every lookup in these tests: their misses are settled.
    """
    return date(2026, 1, 1)


class TestPriceCache(unittest.TestCase):
    """
    Tests for the persistent (ticker, date) -> price cache.
    """

    def setUp(self):
        """
        Create a temporary cache file path and a counting fake fetcher.
        """
        self.tmp = tempfile.mkdtemp(prefix="hft_price_cache_")
        self.path = Path(self.tmp) / "prices.csv"
        self.calls: list[tuple[str, date]] = []
        self.range_calls: list[tuple[str, date, date]] = []

    def tearDown(self):
        """
        Remove the temporary directory.
        """
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fetch(self, ticker: str, day: date):
        """
        Record the call and return a deterministic price (or None for MISS).
        """
        self.calls.append((ticker, day))
        if ticker == "MISS":
            return None
        return 100.0

    @patch("app.stocks.libraries.yfinance.yf.Ticker.history")
    def test_paired_entry_never_supplies_a_stale_exit(self, download):
        """
        An eight-day-old bar is outside the exit lookback even on a combined download.
        """
        start, end = date(2025, 5, 15), date(2025, 8, 14)
        download.side_effect = [
            pd.DataFrame(
                {"High": [12.0, 60.0], "Low": [8.0, 40.0]},
                index=pd.to_datetime(["2025-05-14", "2025-08-06"]),
            ),
            pd.DataFrame({"High": [88.0], "Low": [72.0]}, index=pd.to_datetime(["2025-08-14"])),
        ]
        cache = PriceCache(path=self.path, delisted={})
        self.assertEqual(cache.get("AAA", start, window_end=end), 10.0)
        self.assertEqual(cache.get("AAA", end, window_end=end), 80.0)

    @patch("app.stocks.libraries.yfinance.yf.Ticker.history")
    def test_paired_fallback_entry_does_not_replace_primary_exit(self, download):
        """
        A fallback listing may set the entry but the primary symbol wins again at exit.
        """
        start, end = date(2025, 5, 15), date(2025, 8, 14)
        primary = pd.DataFrame(
            {"High": [110.0], "Low": [90.0]}, index=pd.to_datetime(["2025-08-14"])
        )
        download.side_effect = [
            primary,
            pd.DataFrame({"High": [70.0], "Low": [50.0]}, index=pd.to_datetime(["2025-05-15"])),
            primary,
        ]
        cache = PriceCache(path=self.path, delisted={})
        self.assertEqual(cache.get("QXOPB", start, window_end=end), 60.0)
        self.assertEqual(cache.get("QXOPB", end, window_end=end), 100.0)

    @patch("app.stocks.libraries.yfinance.yf.Ticker.history")
    def test_a_series_on_two_share_bases_is_not_a_return(self, history):
        """
        Yahoo restated only the end of NFE's series for a later 1:50 split: 1.16 became 63.
        """
        from app.stocks.libraries import YFinance
        from app.stocks.price_fetcher import PriceFetcher

        history.return_value = pd.DataFrame(
            {"High": [1.2, 64.0], "Low": [1.1, 62.0]},
            index=pd.to_datetime(["2025-05-15", "2025-08-14"]),
        )
        cache = PriceCache(path=self.path, delisted={})
        with patch.object(PriceFetcher, "get_libraries", return_value=[YFinance]):
            self.assertIsNone(cache.get("NFE", date(2025, 5, 15), window_end=date(2025, 8, 14)))

    def test_a_split_between_two_runs_does_not_fake_a_crash(self):
        """
        After a 10:1 split the providers restate the past: a price stored before it (100)
        must not open the next window, whose close they quote on the new basis (11).
        """
        first, middle, last = date(2025, 5, 15), date(2025, 8, 14), date(2025, 11, 14)
        before = PriceCache(path=self.path, fetch_fn=lambda *_: 100.0, delisted={})
        before.get("AAA", first, window_end=middle)
        before.get("AAA", middle, window_end=middle)
        restated = {middle: 10.0, last: 11.0}
        after = PriceCache(path=self.path, fetch_fn=lambda _, day: restated[day], delisted={})
        self.assertEqual(after.get("AAA", middle, window_end=last), 10.0)
        self.assertEqual(after.get("AAA", last, window_end=last), 11.0)
        self.assertEqual(after.get("AAA", middle, window_end=middle), 100.0)

    def test_a_reassigned_ticker_loses_its_old_prices(self):
        """
        SUPN kept its former company's 50.80 after the symbol passed to another one.
        """
        day = date(2025, 5, 15)
        cache = PriceCache(path=self.path, fetch_fn=lambda *_: 50.8, delisted={})
        for ticker in ("SUPN", "AAA"):
            cache.get(ticker, day)
        forget_prices({"SUPN"}, self.path)
        after = PriceCache(path=self.path, fetch_fn=self._fetch, delisted={})
        self.assertEqual(after.get("SUPN", day), 100.0)
        self.assertEqual(after.get("AAA", day), 50.8)

    def test_a_quarter_end_quote_is_not_the_last_trade(self):
        """
        A window before delisting must use its own last bar, not an earlier quarter close.
        """
        quotes = {("GONE", "2025-07-17"): 149.0, ("GONE", "2025-06-30"): 138.0}
        cache = PriceCache(path=self.path, delisted=quotes, range_fetch_fn=self._fetch_range)
        start = date(2025, 5, 15)
        self.assertEqual(cache.last_in_range("GONE", start, date(2025, 7, 16)), 42.0)
        self.assertEqual(cache.last_in_range("GONE", start, date(2025, 7, 17)), 149.0)

    @patch("time.sleep")
    @patch("app.stocks.libraries.yfinance.yf.Ticker.history")
    def test_yahoo_suffix_failure_does_not_settle_a_price_gap(self, history, _sleep):
        """
        A timeout on the secondary listing must leave both lookup types retryable.
        """
        from app.stocks.libraries import YFinance
        from app.stocks.price_fetcher import PriceFetcher

        start, end = date(2025, 5, 15), date(2025, 8, 14)
        cache = PriceCache(path=self.path, delisted={}, today_fn=LATER)
        with patch.object(PriceFetcher, "get_libraries", return_value=[YFinance]):
            for daily in (True, False):
                with self.subTest(daily=daily):
                    history.side_effect = [pd.DataFrame(), TimeoutError()] * 2
                    if daily:
                        self.assertIsNone(cache.get("QXOPB", start))
                    else:
                        self.assertIsNone(cache.last_in_range("QXOPB", start, end))
                    retry = PriceCache(
                        path=self.path,
                        fetch_fn=self._fetch,
                        range_fetch_fn=self._fetch_range,
                        delisted={},
                    )
                    if daily:
                        self.assertEqual(retry.get("QXOPB", start), 100.0)
                    else:
                        self.assertEqual(retry.last_in_range("QXOPB", start, end), 42.0)

    def test_delisted_quotes_win_over_a_recorded_miss(self):
        """
        An acquired stock is priced at its last trade even after providers' misses were settled.
        """
        self.path.write_text(
            'ticker,date,price\n"GONE","2025-06-30",""\n"GONE","2025-06-30..2025-09-30",""\n',
            encoding="utf-8",
        )
        quotes = {
            ("GONE", "2025-06-30"): 138.0,
            ("GONE", "2025-07-16"): 147.0,
            ("GONE", "2025-07-17"): 149.0,
        }
        cache = PriceCache(path=self.path, fetch_fn=self._fetch, delisted=quotes)
        start, end = date(2025, 6, 30), date(2025, 9, 30)
        self.assertEqual(cache.get("GONE", start), 138.0)
        self.assertEqual(cache.last_in_range("GONE", start, end), 149.0)
        self.assertEqual(self.calls, [])

    def test_recent_missing_or_invalid_prices_are_retried_not_persisted(self):
        for bad in (None, 0.0, -1.0, float("nan"), float("inf")):
            with self.subTest(price=bad):
                calls: list[str] = []

                def fetch(ticker, _day, bad=bad, calls=calls):
                    """
                    Return the bad quote and count calls.
                    """
                    calls.append(ticker)
                    return bad

                cache = PriceCache(path=self.path, fetch_fn=fetch, today_fn=RECENT)
                self.assertIsNone(cache.get("BAD", date(2025, 5, 15)))
                self.assertIsNone(cache.get("BAD", date(2025, 5, 15)))
                self.assertEqual(len(calls), 2)
                self.assertFalse(self.path.exists())

    def test_bad_rows_already_on_disk_are_ignored(self):
        """
        Zero/NaN rows written by an older version are dropped on load and refetched.
        """
        self.path.write_text(
            'ticker,date,price\n"AAA","2025-05-15","0.0"\n"BBB","2025-05-15","nan"\n',
            encoding="utf-8",
        )
        cache = PriceCache(path=self.path, fetch_fn=self._fetch)
        self.assertEqual(cache.get("AAA", date(2025, 5, 15)), 100.0)
        self.assertEqual(cache.get("BBB", date(2025, 5, 15)), 100.0)
        self.assertEqual(len(self.calls), 2)

    def test_cached_price_does_not_refetch_in_memory_or_after_reload(self):
        day = date(2025, 5, 15)
        cache = PriceCache(path=self.path, fetch_fn=self._fetch)
        self.assertEqual(cache.get("AAA", day), 100.0)
        with self.subTest("in memory"):
            cache.get("AAA", day)
            self.assertEqual(len(self.calls), 1)
        with self.subTest("after reload"):
            self.calls.clear()
            reloaded = PriceCache(path=self.path, fetch_fn=self._fetch)
            self.assertEqual(reloaded.get("AAA", day), 100.0)
            self.assertEqual(len(self.calls), 0)

    def _fetch_range(self, ticker: str, start: date, end: date):
        """
        Record the range call and return a deterministic last bar (or None for MISS).
        """
        self.range_calls.append((ticker, start, end))
        if ticker == "MISS":
            return None
        return 42.0

    def test_range_lookup_is_persisted_and_reloaded(self):
        """
        A found last-bar price is cached per (ticker, window): a re-run is a cache hit.
        """
        start, end = date(2025, 5, 15), date(2025, 8, 14)
        cache = PriceCache(path=self.path, fetch_fn=self._fetch, range_fetch_fn=self._fetch_range)
        self.assertEqual(cache.last_in_range("GONE", start, end), 42.0)
        reloaded = PriceCache(
            path=self.path, fetch_fn=self._fetch, range_fetch_fn=self._fetch_range
        )
        self.assertEqual(reloaded.last_in_range("GONE", start, end), 42.0)
        self.assertEqual(self.range_calls, [("GONE", start, end)])
        self.assertEqual(self.calls, [])

    def test_range_key_does_not_shadow_a_daily_price(self):
        """
        A cached window price is never served as the price of a single day.
        """
        start, end = date(2025, 5, 15), date(2025, 8, 14)
        cache = PriceCache(path=self.path, fetch_fn=self._fetch, range_fetch_fn=self._fetch_range)
        cache.last_in_range("AAA", start, end)
        self.assertEqual(cache.get("AAA", end), 100.0)

    def test_range_miss_is_not_persisted(self):
        """
        A window with no bar is returned as missing and not cached.
        """
        start, end = date(2025, 5, 15), date(2025, 8, 14)
        cache = PriceCache(
            path=self.path,
            fetch_fn=self._fetch,
            range_fetch_fn=self._fetch_range,
            today_fn=lambda: date(2025, 8, 15),
        )
        self.assertIsNone(cache.last_in_range("MISS", start, end))
        self.assertFalse(self.path.exists())

    def test_settled_miss_is_remembered_across_runs(self):
        """
        A price still missing weeks later is recorded, so a new run never refetches it.
        """
        first = PriceCache(path=self.path, fetch_fn=self._fetch, today_fn=LATER)
        self.assertIsNone(first.get("MISS", date(2025, 5, 15)))
        second = PriceCache(path=self.path, fetch_fn=self._fetch, today_fn=LATER)
        self.assertIsNone(second.get("MISS", date(2025, 5, 15)))
        self.assertEqual(len(self.calls), 1)

    def test_settled_range_miss_is_remembered(self):
        """
        A window with no bar, closed weeks ago, is not asked again.
        """
        start, end = date(2025, 5, 15), date(2025, 8, 14)
        for _ in range(2):
            cache = PriceCache(
                path=self.path,
                fetch_fn=self._fetch,
                range_fetch_fn=self._fetch_range,
                today_fn=LATER,
            )
            self.assertIsNone(cache.last_in_range("MISS", start, end))
        self.assertEqual(len(self.range_calls), 1)

    def test_recorded_miss_never_reads_as_a_price(self):
        """
        A miss row on disk does not shadow or fake a valid price for another key.
        """
        PriceCache(path=self.path, fetch_fn=self._fetch, today_fn=LATER).get(
            "MISS", date(2025, 5, 15)
        )
        cache = PriceCache(path=self.path, fetch_fn=self._fetch, today_fn=LATER)
        self.assertEqual(cache.get("AAA", date(2025, 5, 15)), 100.0)

    def test_a_miss_while_a_provider_failed_is_never_settled(self):
        """
        A lookup a provider could not answer (blocked, timed out, rate-limited) says
        nothing about the price: it is retried next run instead of recorded as missing.
        """
        from app.stocks.lookup_status import note_provider_failure

        def failing(*_args):
            """
            A fetcher whose provider failed before answering.
            """
            self.calls.append(_args[:2])
            note_provider_failure()

        start, end = date(2025, 5, 15), date(2025, 8, 14)
        for _ in range(2):
            cache = PriceCache(
                path=self.path, fetch_fn=failing, range_fetch_fn=failing, today_fn=LATER
            )
            self.assertIsNone(cache.get("OLO", start))
            self.assertIsNone(cache.last_in_range("OLO", start, end))
        self.assertEqual(len(self.calls), 4)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
