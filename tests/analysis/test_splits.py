import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.analysis.splits import (
    _paced,
    detect_splits,
    factors_across_cusip_changes,
    factors_between,
    rebuild_split_registry,
    splits_for_transition,
    unregistered_splits,
)
from app.database.splits import load_split_factors
from scripts import gen_splits


def _position(fund, cusip, shares, price, shares_previous, price_previous):
    """
    Builds one holder row in the shape detect_splits consumes.
    """
    return {
        "Fund": fund,
        "CUSIP": cusip,
        "Shares": shares,
        "Value": shares * price,
        "Shares_previous": shares_previous,
        "Value_previous": shares_previous * price_previous,
    }


class TestDetectSplits(unittest.TestCase):
    def test_detects_forward_split_from_agreeing_holders(self):
        # 10:1 split: three untouched holders land on exactly 10x the share
        # count at a tenth of the price. A fourth holder also traded.
        positions = pd.DataFrame(
            [
                _position("Alpha", "SPLIT0001", 40000, 12.0, 4000, 110.0),
                _position("Beta", "SPLIT0001", 96000, 12.0, 9600, 110.0),
                _position("Gamma", "SPLIT0001", 15000, 12.0, 1500, 110.0),
                _position("Delta", "SPLIT0001", 30000, 12.0, 1000, 110.0),
            ]
        )

        self.assertEqual(detect_splits(positions), {"SPLIT0001": 10.0})

    def test_detects_reverse_split(self):
        positions = pd.DataFrame(
            [
                _position("Alpha", "SPLIT0002", 500, 40.0, 2500, 9.0),
                _position("Beta", "SPLIT0002", 1200, 40.0, 6000, 9.0),
                _position("Gamma", "SPLIT0002", 80, 40.0, 400, 9.0),
            ]
        )

        self.assertEqual(detect_splits(positions), {"SPLIT0002": 0.2})

    def test_ignores_holders_that_merely_doubled_their_positions(self):
        # Three funds doubling into a flat price is ordinary accumulation: the
        # price did not halve, so no split happened.
        positions = pd.DataFrame(
            [
                _position("Alpha", "TRADE0001", 8000, 50.0, 4000, 48.0),
                _position("Beta", "TRADE0001", 2000, 50.0, 1000, 48.0),
                _position("Gamma", "TRADE0001", 30000, 50.0, 15000, 48.0),
            ]
        )

        self.assertEqual(detect_splits(positions), {})

    def test_requires_three_agreeing_holders(self):
        positions = pd.DataFrame(
            [
                _position("Alpha", "SPLIT0003", 40000, 12.0, 4000, 110.0),
                _position("Beta", "SPLIT0003", 96000, 12.0, 9600, 110.0),
            ]
        )

        self.assertEqual(detect_splits(positions), {})

    def test_snaps_factor_to_a_simple_ratio(self):
        # Rounded share counts leave holders a hair apart; the reported factor
        # must still be exactly 3, or untouched holders would show a residual
        # delta once the previous quarter is rescaled.
        positions = pd.DataFrame(
            [
                _position("Alpha", "SPLIT0004", 12001, 20.0, 4000, 61.0),
                _position("Beta", "SPLIT0004", 29999, 20.0, 10000, 61.0),
                _position("Gamma", "SPLIT0004", 4502, 20.0, 1500, 61.0),
            ]
        )

        self.assertEqual(detect_splits(positions), {"SPLIT0004": 3.0})

    def test_snaps_a_factor_that_is_simple_only_over_a_large_denominator(self):
        # Holders agreeing near 4.98 describe a 5:1 split, not a 249/50 one:
        # a factor is simple in its numerator too, or nothing snaps.
        positions = pd.DataFrame(
            [
                _position("Alpha", "SPLIT0005", 49800, 24.0, 10000, 119.0),
                _position("Beta", "SPLIT0005", 12450, 24.0, 2500, 119.0),
                _position("Gamma", "SPLIT0005", 4482, 24.0, 900, 119.0),
            ]
        )

        self.assertEqual(detect_splits(positions), {"SPLIT0005": 5.0})

    def test_returns_empty_for_an_empty_frame(self):
        positions = pd.DataFrame(
            columns=["Fund", "CUSIP", "Shares", "Value", "Shares_previous", "Value_previous"]
        )

        self.assertEqual(detect_splits(positions), {})


class TestUnregisteredSplits(unittest.TestCase):
    def test_reports_only_splits_missing_from_the_registry(self):
        detected = [
            {"Quarter": "2026Q2", "CUSIP": "146869102", "Ticker": "CVNA", "Factor": 5.0},
            {"Quarter": "2026Q3", "CUSIP": "64110L106", "Ticker": "NFLX", "Factor": 2.0},
        ]
        registry = {"2026Q2": {"146869102": 5.0}}

        self.assertEqual(
            unregistered_splits(detected, registry),
            [{"Quarter": "2026Q3", "CUSIP": "64110L106", "Ticker": "NFLX", "Factor": 2.0}],
        )

    def test_a_changed_factor_counts_as_unregistered(self):
        detected = [{"Quarter": "2026Q2", "CUSIP": "146869102", "Ticker": "CVNA", "Factor": 5.0}]
        registry = {"2026Q2": {"146869102": 4.0}}

        self.assertEqual(unregistered_splits(detected, registry), detected)


class TestSplitsForTransition(unittest.TestCase):
    def _positions(self, ratio=10.0, price_ratio=0.1, holders=3):
        """
        Builds holders of one security whose share counts all moved by ratio.
        """
        return pd.DataFrame(
            [
                _position(
                    f"Fund{i}",
                    "SPLIT0001",
                    int(1000 * (i + 1) * ratio),
                    100.0 * price_ratio,
                    1000 * (i + 1),
                    100.0,
                )
                | {"Ticker": "SPLT"}
                for i in range(holders)
            ]
        )

    def test_records_a_split_the_provider_confirms_inside_the_quarter(self):
        rows = splits_for_transition(
            self._positions(), "2026Q2", lambda _ticker: [(date(2026, 5, 8), 10.0)]
        )

        self.assertEqual(
            rows,
            [
                {
                    "Quarter": "2026Q2",
                    "Date": "2026-05-08",
                    "CUSIP": "SPLIT0001",
                    "Ticker": "SPLT",
                    "Factor": 10.0,
                }
            ],
        )

    def test_no_provider_split_in_the_quarter_overrules_the_filings(self):
        positions = self._positions()
        for reported in ([(date(2026, 3, 31), 10.0)], []):
            with self.subTest(reported=reported):
                rows = splits_for_transition(
                    positions, "2026Q2", lambda _ticker, reported=reported: reported
                )
                self.assertEqual(rows, [])

    def test_compounds_two_splits_in_the_same_quarter(self):
        rows = splits_for_transition(
            self._positions(),
            "2026Q2",
            lambda _ticker: [(date(2026, 4, 10), 2.0), (date(2026, 6, 2), 5.0)],
        )

        self.assertEqual(rows[0]["Factor"], 10.0)
        self.assertEqual(rows[0]["Date"], "2026-06-02")

    def test_falls_back_to_holder_agreement_when_the_lookup_fails(self):
        rows = splits_for_transition(self._positions(), "2026Q2", lambda _ticker: None)

        # A row inferred from holders carries no ex-date; that is what marks it.
        self.assertEqual(rows[0]["Factor"], 10.0)
        self.assertEqual(rows[0]["Date"], "")

    def test_a_failed_lookup_without_agreement_records_nothing(self):
        rows = splits_for_transition(self._positions(holders=1), "2026Q2", lambda _ticker: None)

        self.assertEqual(rows, [])

    def _holders(self, ratios, price_ratio):
        """
        Builds holders of one security with the given per-holder share ratios.
        """
        return pd.DataFrame(
            [
                _position(
                    f"Fund{i}", "SPLIT0001", int(1000 * ratio), 100.0 * price_ratio, 1000, 100.0
                )
                | {"Ticker": "SPLT"}
                for i, ratio in enumerate(ratios)
            ]
        )

    def test_rejects_a_factor_the_filed_share_counts_do_not_confirm(self):
        # A spinoff: Yahoo records a price-basis adjustment as a split, but the
        # share counts never moved. Applying it would erase real positions.
        rows = splits_for_transition(
            self._holders([1.0, 1.0, 1.29, 2.22], 0.42),
            "2025Q4",
            lambda _ticker: [(date(2025, 11, 3), 2.39)],
        )

        self.assertEqual(rows, [])

    def test_a_reverse_split_shows_through_a_crash_or_the_holders_trades(self):
        """
        XFOR fell 73% around its 1:30 split while its only holder sold a third; BCAB halved.
        """
        for shares, price, factor in (
            (0.021, 7.94, 1 / 30),
            (0.02, 25.9, 0.02),
            (22.5, 34.7, 0.02),
        ):
            with self.subTest(shares=shares):
                rows = splits_for_transition(
                    self._holders([shares], price),
                    "2025Q2",
                    lambda _ticker, factor=factor: [(date(2025, 4, 28), factor)],
                )
                self.assertEqual([row["Factor"] for row in rows], [factor])

    def test_rejects_a_factor_inside_the_ordinary_trading_band(self):
        # A ~1% stock dividend is not a split; treating it as one would put a
        # residual delta on every untouched holder.
        rows = splits_for_transition(
            self._holders([0.585, 0.989, 1.01, 1.01], 0.99),
            "2025Q2",
            lambda _ticker: [(date(2025, 5, 12), 1.009)],
        )

        self.assertEqual(rows, [])

    def test_accepts_a_factor_holders_confirm_only_roughly(self):
        # Holders that also traded across the split land near the factor, not
        # on it: the median is what has to agree, not any single holder.
        rows = splits_for_transition(
            self._holders([14.662, 15.364], 1 / 15),
            "2025Q2",
            lambda _ticker: [(date(2025, 6, 9), 15.0)],
        )

        self.assertEqual(rows[0]["Factor"], 15.0)

    def test_securities_that_did_not_move_are_never_looked_up(self):
        looked_up = []

        def provider(ticker):
            looked_up.append(ticker)
            return []

        splits_for_transition(self._positions(ratio=1.05, price_ratio=1.0), "2026Q2", provider)

        self.assertEqual(looked_up, [])


class TestFactorsAcrossCusipChanges(unittest.TestCase):
    """
    A position that moved to another CUSIP: which factor puts both share counts on one basis.
    """

    def _changes(self, ratios, price_ratio):
        """
        Builds holders whose position moved to CUSIP NEW000001 with the given share ratios.
        """
        return pd.DataFrame(
            [
                _position(f"Fund{i}", "NEW000001", 1000 * ratio, 100.0 * price_ratio, 1000, 100.0)
                | {"Ticker": "SPLT"}
                for i, ratio in enumerate(ratios)
            ]
        )

    def test_factor_by_evidence(self):
        """
        Each case is a CUSIP change seen in the 13Fs; None leaves the comparison on values.
        """
        day = date(2026, 6, 24)
        # name: (share ratios, filed price ratio, provider splits, market price ratio, factor)
        cases = {
            "DD, reverse split": ([0.519, 0.333, 0.054, 0.271], 2.96, [(day, 1 / 3)], None, 1 / 3),
            "AZN, two of four holders bought": (
                [1.089, 0.486, 0.951, 0.451],
                2.145,
                [(day, 0.5)],
                None,
                0.5,
            ),
            "HON, reverse split on a spin-off's day": (
                [0.4995, 0.4989, 0.4984, 0.8, 0.709],
                0.991,
                [(day, 0.9535)],
                None,
                0.5,
            ),
            "spin-off alone": ([1.0, 1.0, 1.3], 0.42, [(day, 2.39)], None, None),
            "KEEL, the price tripled": ([1.34, 0.585, 1.0, 1.148], 2.94, [], 2.9, 1.0),
            "split before the quarter, price tripled": (
                [1.0, 1.1],
                2.94,
                [(date(2025, 1, 2), 0.1)],
                2.9,
                1.0,
            ),
            "merger at a ratio": ([0.603, 0.363], 1.417, [], 0.854, None),
            "stock the market no longer quotes": ([0.04, 0.03], 26.0, [], None, None),
            "reverse split the provider missed": ([0.1, 0.12], 11.0, [], 11.0, None),
            "ordinary quarter": ([1.0, 1.05], 1.19, [], 1.19, None),
            "failed lookup, holders agree": ([0.1, 0.1, 0.1], 10.5, None, None, 0.1),
            "failed lookup, one holder": ([0.1], 10.5, None, None, None),
        }
        for name, (ratios, price_ratio, splits, market, factor) in cases.items():
            with self.subTest(name):
                rows = factors_across_cusip_changes(
                    self._changes(ratios, price_ratio),
                    "2026Q2",
                    lambda _ticker, splits=splits: splits,
                    lambda _ticker, _start, _end, market=market: market,
                )
                self.assertEqual(
                    [(row["CUSIP"], row["Factor"]) for row in rows],
                    [] if factor is None else [("NEW000001", factor)],
                )


class TestCusipChangePairing(unittest.TestCase):
    """
    Which positions of two quarters the scan reads as one security under a new CUSIP.
    """

    # Ticker T under CUSIP OLD, then NEW after a 1:5 reverse split; same for the other rows.
    OLD, NEW, BOND = "TC1111108", "TC2222106", "TC3333AB3"

    def _scan(self, previous, current):
        """
        Registry rows found between two quarters given as (fund, CUSIP, shares, price) rows.
        """
        frames = {
            quarter: pd.DataFrame(
                [
                    {"Fund": f, "CUSIP": c, "Ticker": "SPLT", "Shares": s, "Value": s * p}
                    for f, c, s, p in rows
                ]
            )
            for quarter, rows in (("2026Q1", previous), ("2026Q2", current))
        }
        with (
            patch("app.analysis.splits.PROVIDER_PACING_SECONDS", 0),
            patch("app.analysis.splits.get_all_quarters", return_value=list(frames)),
            patch("app.analysis.splits._quarter_positions", frames.__getitem__),
        ):
            rows, _ = rebuild_split_registry(
                provider=lambda _ticker: [(date(2026, 5, 8), 0.2)],
                price_move=lambda *_: None,
                funds=["Alpha"],
            )
        return [(row["CUSIP"], row["Factor"]) for row in rows]

    def test_pairs_only_an_unambiguous_equity_change(self):
        """
        The factor goes under the new CUSIP; a bond, two candidates or a CUSIP already in use do not pair.
        """
        old, new, bond = self.OLD, self.NEW, self.BOND
        cases = {
            "changed": ([("Alpha", old, 1000, 10)], [("Alpha", new, 200, 50)], [(new, 0.2)]),
            "closed row kept on file": (
                [("Alpha", old, 1000, 10)],
                [("Alpha", new, 200, 50), ("Alpha", old, 0, 0)],
                [(new, 0.2)],
            ),
            "bond": ([("Alpha", bond, 1000, 10)], [("Alpha", new, 200, 50)], []),
            "two candidates": (
                [("Alpha", old, 1000, 10), ("Alpha", "TC4444105", 1000, 10)],
                [("Alpha", new, 200, 50)],
                [],
            ),
            "different funds": ([("Beta", old, 1000, 10)], [("Alpha", new, 200, 50)], []),
            "late update of a CUSIP others already filed": (
                [("Alpha", old, 1000, 10), ("Beta", new, 200, 50)],
                [("Alpha", new, 200, 50), ("Beta", new, 200, 50)],
                [],
            ),
        }
        for name, (previous, current, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(self._scan(previous, current), expected)


class TestProviderPacing(unittest.TestCase):
    def test_slow_and_failed_lookups_count_towards_spacing(self):
        """
        A failed lookup stays unknown and a slow one doesn't incur a second full wait.
        """
        clock = 0.0
        starts = []

        def advance(seconds):
            """
            Simulate elapsed time without waiting.
            """
            nonlocal clock
            clock += seconds

        def provider(ticker):
            """
            Record real request starts, including the failed first request.
            """
            starts.append(clock)
            advance(0.25 if ticker == "AAA" else 2.0)
            return None if ticker == "AAA" else []

        with patch("app.analysis.splits.time") as timer:
            timer.monotonic.side_effect = lambda: clock
            timer.sleep.side_effect = advance
            lookup = _paced(provider, 1.0)
            self.assertIsNone(lookup("AAA"))
            self.assertIsNone(lookup("AAA"))
            self.assertEqual(lookup("BBB"), [])
            lookup("CCC")
        self.assertEqual(starts, [0.0, 1.0, 3.0])


class TestIncrementalRebuild(unittest.TestCase):
    QUARTERS = ["2025Q4", "2026Q1", "2026Q2"]

    def _positions(self, quarter):
        """
        A single holder whose share count is unchanged, so nothing is a candidate.
        """
        return pd.DataFrame(
            [
                {
                    "Fund": "Alpha",
                    "CUSIP": "AAA000001",
                    "Ticker": "AAA",
                    "Shares": 1000,
                    "Value": 50000.0,
                }
            ]
        )

    @patch("app.analysis.splits.splits_for_transition", return_value=[])
    @patch("app.analysis.splits.get_all_quarters")
    def test_scans_only_requested_transitions_or_all_by_default(
        self, mock_quarters, mock_transition
    ):
        mock_quarters.return_value = self.QUARTERS
        with patch("app.analysis.splits._quarter_positions", self._positions):
            for requested, expected in ((None, ["2026Q1", "2026Q2"]), (["2026Q2"], ["2026Q2"])):
                with self.subTest(quarters=requested):
                    mock_transition.reset_mock()
                    rebuild_split_registry(provider=lambda _t: [], quarters=requested)
                    scanned = [call.args[1] for call in mock_transition.call_args_list]
                    self.assertEqual(scanned, expected)


class TestFundScopedScan(unittest.TestCase):
    @staticmethod
    def _positions(quarter):
        """
        AAA split 2:1 in 2026Q2 and is held by both funds; BBB also did, but only Beta holds it.
        """
        shares, price = (200, 50.0) if quarter == "2026Q2" else (100, 100.0)
        rows = [("Alpha", "AAA"), ("Beta", "AAA"), ("Beta", "BBB")]
        return pd.DataFrame(
            [
                {"Fund": f, "CUSIP": c, "Ticker": c, "Shares": shares, "Value": shares * price}
                for f, c in rows
            ]
        )

    @patch("app.analysis.splits.PROVIDER_PACING_SECONDS", 0)
    @patch("app.analysis.splits.get_all_quarters", return_value=["2026Q2", "2026Q1"])
    def test_looks_up_only_the_securities_the_fund_holds(self, _quarters):
        asked = []

        def provider(ticker):
            asked.append(ticker)
            return [(date(2026, 5, 8), 2.0)]

        with patch("app.analysis.splits._quarter_positions", self._positions):
            found, _ = rebuild_split_registry(provider=provider, funds=["Alpha"])

        self.assertEqual(asked, ["AAA"])
        self.assertEqual([(row["CUSIP"], row["Factor"]) for row in found], [("AAA", 2.0)])


class TestSplitCommand(unittest.TestCase):
    def setUp(self):
        """
        Alpha's split predates the latest quarter, when it no longer filed.
        """
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("app.database.DB_FOLDER", str(self.root)))
        self.enterContext(
            patch(
                "app.stocks.libraries.yfinance.YFinance.get_splits",
                return_value=[(date(2026, 2, 2), 2.0)],
            )
        )
        (self.root / "hedge_funds.csv").write_text(
            "Fund,CIK\nAlpha,1\nBeta,2\n", encoding="utf-8", newline="\n"
        )
        for quarter, shares in (("2025Q4", 100), ("2026Q1", 200), ("2026Q2", 200)):
            folder = self.root / quarter
            folder.mkdir()
            for fund in ["Beta"] if quarter == "2026Q2" else ["Alpha", "Beta"]:
                (folder / f"{fund}.csv").write_text(
                    f"CUSIP,Ticker,Shares,Value\nABC000001,ABC,{shares},10000\n",
                    encoding="utf-8",
                    newline="\n",
                )

    def test_fund_scan_finds_splits_before_the_latest_quarter(self):
        """
        Adding a fund must account for its earlier transitions too.
        """
        with patch("sys.argv", ["gen-splits", "--fund", "Alpha"]):
            gen_splits.main()
        self.assertEqual(load_split_factors(), {"2026Q1": {"ABC000001": 2.0}})

    def test_unknown_fund_fails_before_writing(self):
        """
        A typo in one of several funds must not silently produce a partial registry.
        """
        with (
            patch("sys.argv", ["gen-splits", "--fund", "Beta", "--fund", "Alpa"]),
            self.assertRaises(SystemExit) as stopped,
        ):
            gen_splits.main()
        self.assertNotEqual(stopped.exception.code, 0)
        self.assertFalse((self.root / "splits.csv").exists())

    def test_skipped_quarters_survive_but_a_completed_empty_scan_replaces(self):
        """
        A missing predecessor and an empty quarter are not evidence against old splits.
        """
        (self.root / "2026Q3").mkdir()
        (self.root / "splits.csv").write_text(
            "Quarter,Date,CUSIP,Ticker,Factor\n2025Q4,,A,A,2\n2026Q2,,B,B,3\n2026Q3,,C,C,4\n",
            encoding="utf-8",
            newline="\n",
        )
        with patch("sys.argv", ["gen-splits", "2025Q4", "2026Q2", "2026Q3"]):
            gen_splits.main()
        self.assertEqual(load_split_factors(), {"2025Q4": {"A": 2}, "2026Q3": {"C": 4}})


class TestFactorsBetween(unittest.TestCase):
    REGISTRY = {
        "2026Q1": {"AAA000001": 2.0, "BBB000002": 10.0},
        "2026Q2": {"AAA000001": 3.0},
    }

    def test_compounds_splits_since_the_previous_filing(self):
        # Skipping 2026Q1 includes its splits in the comparison against 2025Q4.
        for previous, expected in (
            ("2026Q1", {"AAA000001": 3.0}),
            ("2025Q4", {"AAA000001": 6.0, "BBB000002": 10.0}),
            (None, {}),
        ):
            with self.subTest(previous=previous):
                self.assertEqual(factors_between(self.REGISTRY, previous, "2026Q2"), expected)

    def test_spans_a_year_boundary(self):
        registry = {"2026Q1": {"AAA000001": 2.0}}
        self.assertEqual(factors_between(registry, "2025Q3", "2026Q1"), {"AAA000001": 2.0})


if __name__ == "__main__":
    unittest.main()
