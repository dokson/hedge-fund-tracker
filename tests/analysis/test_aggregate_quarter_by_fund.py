import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.analysis.stocks import aggregate_quarter_by_fund, fund_analysis, quarter_analysis

_STOCKS = pd.DataFrame(
    [
        {"CUSIP": "C1", "Ticker": "AAPL", "Company": "Apple", "Industry": "x"},
        {"CUSIP": "C2", "Ticker": "AAPL", "Company": "Apple", "Industry": "x"},
        {"CUSIP": "C3", "Ticker": "MSFT", "Company": "Microsoft", "Industry": "x"},
        {"CUSIP": "C4", "Ticker": "TSLA", "Company": "Tesla", "Industry": "x"},
    ]
).set_index("CUSIP")


def _row(fund, cusip, shares, delta_shares, value, delta_value, pct):
    """
    Builds a per-CUSIP quarterly row as consumed by aggregate_quarter_by_fund.
    """
    return {
        "Fund": fund,
        "CUSIP": cusip,
        "Ticker": "IGNORED",  # dropped and re-joined from the stocks master
        "Company": "IGNORED",
        "Shares": shares,
        "Delta_Shares": delta_shares,
        "Value_Num": value,
        "Delta_Value_Num": delta_value,
        "Portfolio_Pct": pct,
    }


@patch("app.analysis.stocks.load_stocks", return_value=_STOCKS)
class TestAggregateQuarterByFund(unittest.TestCase):
    def test_missing_schedule_still_recomputes_weights(self, _stocks):
        """
        The current book remains usable without optional non-quarterly activity.
        """
        with tempfile.TemporaryDirectory() as tmp, patch("app.database.DB_FOLDER", tmp):
            folder = Path(tmp) / "2026Q1"
            folder.mkdir()
            (folder / "Alpha.csv").write_text(
                "CUSIP,Ticker,Company,Shares,Delta_Shares,Value,Delta_Value,Delta,Portfolio%\n"
                "C1,AAPL,Apple,10,1,1K,100,+11%,33%\n"
                "C3,MSFT,Microsoft,20,20,2K,2K,NEW,67%\n",
                encoding="utf-8",
                newline="\n",
            )
            for unreadable in (False, True):
                with self.subTest(unreadable=unreadable):
                    if unreadable:
                        (Path(tmp) / "non_quarterly.csv").write_bytes(b"\xff")
                    result = fund_analysis("Alpha", "2026Q1").set_index("Ticker")
                    self.assertAlmostEqual(result["Portfolio_Pct"]["AAPL"], 100 / 3)
                    self.assertEqual(result.loc["MSFT", "Shares"], 20)
                    self.assertEqual(result.loc["MSFT", "Delta"], "NEW")

    def test_unreadable_quarter_has_no_positions(self, _stocks):
        """
        An unreadable quarter is an empty leaderboard, not an exception.
        """
        with tempfile.TemporaryDirectory() as tmp, patch("app.database.DB_FOLDER", tmp):
            folder = Path(tmp) / "2026Q1"
            folder.mkdir()
            (folder / "Alpha.csv").touch()
            self.assertEqual(quarter_analysis("2026Q1")["Ticker"].tolist(), [])

    def test_form_4_without_cusip_survives_the_quarter_view(self, _stocks):
        """
        A Form 4 with a known ticker still identifies a position without a stock master row.
        """
        with tempfile.TemporaryDirectory() as tmp, patch("app.database.DB_FOLDER", tmp):
            (Path(tmp) / "2026Q1").mkdir()
            (Path(tmp) / "non_quarterly.csv").write_text(
                "Fund,CUSIP,Ticker,Company,Shares,Value,Avg_Price,Date,Filing_Date\n"
                "Alpha,,ACME,Acme,100,1.2K,12,2026-04-04,2026-04-05\n",
                encoding="utf-8",
                newline="\n",
            )
            result = fund_analysis("Alpha", "2026Q1")
            self.assertEqual(result["Ticker"].tolist(), ["ACME"])
            self.assertEqual(result.iloc[0]["Value"], 1200)

    def test_multiple_cusips_same_ticker_are_merged(self, _stocks):
        """
        Two CUSIPs of one ticker within a fund collapse into a single ticker
        row with summed shares, value and portfolio percentage.
        """
        df = pd.DataFrame(
            [
                _row("FundA", "C1", 1000, 100, 50000, 5000, 4.0),
                _row("FundA", "C2", 500, 0, 25000, 0, 2.0),
            ]
        )

        result = aggregate_quarter_by_fund(df)

        self.assertEqual(len(result), 1)
        row = result.iloc[0]
        self.assertEqual(row["Ticker"], "AAPL")
        self.assertEqual(row["Shares"], 1500)
        self.assertEqual(row["Delta_Shares"], 100)
        self.assertEqual(row["Value"], 75000)
        self.assertEqual(row["Portfolio_Pct"], 6.0)

    def test_delta_labels(self, _stocks):
        """
        Delta is NEW for a fresh position, CLOSE when fully sold, NO CHANGE
        when shares are unchanged, and a signed percentage otherwise.
        """
        df = pd.DataFrame(
            [
                _row("FundA", "C1", 1000, 1000, 50000, 50000, 4.0),  # NEW
                _row("FundA", "C3", 0, -800, 0, -40000, 0.0),  # CLOSE
                _row("FundA", "C4", 600, 0, 30000, 0, 3.0),  # NO CHANGE
            ]
        )

        result = aggregate_quarter_by_fund(df).set_index("Ticker")

        self.assertEqual(result.loc["AAPL", "Delta"], "NEW")
        self.assertEqual(result.loc["MSFT", "Delta"], "CLOSE")
        self.assertEqual(result.loc["TSLA", "Delta"], "NO CHANGE")

    def test_fund_concentration_ratio_sums_top_holdings(self, _stocks):
        """
        Fund_Concentration_Ratio is the summed portfolio percentage of a
        fund's top holdings (≤10), identical for every row of that fund.
        """
        df = pd.DataFrame(
            [
                _row("FundA", "C1", 1000, 0, 50000, 0, 30.0),
                _row("FundA", "C3", 500, 0, 25000, 0, 20.0),
            ]
        )

        result = aggregate_quarter_by_fund(df)

        self.assertTrue((result["Fund_Concentration_Ratio"] == 50.0).all())


if __name__ == "__main__":
    unittest.main()
