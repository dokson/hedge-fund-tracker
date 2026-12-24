import unittest
from unittest.mock import patch

import pandas as pd

from app.analysis.smart_scores import _components, score_core
from app.analysis.stocks import aggregate_quarter_by_fund, aggregate_stock_level


def make_stock_df(*rows: tuple[int, int, int, float]) -> pd.DataFrame:
    """
    A stock-level frame from (holders, buyers, sellers, summed weight) rows.
    """
    columns = ["Stock_Holder_Count", "Stock_Buyer_Count", "Stock_Seller_Count", "Stock_Weight"]
    return pd.DataFrame(rows, columns=pd.Index(columns))


class TestScoreCore(unittest.TestCase):
    CROWD = ((70, 37, 35, 40.0), (12, 9, 1, 9.0), (8, 3, 5, 6.0), (3, 0, 0, 1.5), (0, 0, 2, 0.0))

    def test_a_purchase_never_lowers_a_score_and_a_sale_never_raises_it(self):
        """
        An average over the holders fell when a fund opened a small position.
        """
        before = score_core(make_stock_df(*self.CROWD))
        for index, (holders, buyers, sellers, weight) in enumerate(self.CROWD):
            for change, sign in (
                ((holders + 1, buyers + 1, sellers, weight + 0.01), 1),
                ((max(holders - 1, 0), buyers, sellers + 1, max(weight - 0.01, 0.0)), -1),
            ):
                with self.subTest(stock=index, bought=sign > 0):
                    rows = [*self.CROWD]
                    rows[index] = change
                    after = score_core(make_stock_df(*rows))
                    self.assertGreaterEqual(sign * (after[index] - before[index]), 0)

    def test_a_near_tie_among_many_traders_leans_less_than_a_clear_side(self):
        """
        Two net buyers out of 72 trades say less than two out of eight.
        """
        momentum = _components(make_stock_df((70, 37, 35, 1.0), (8, 5, 3, 1.0), (8, 4, 4, 1.0)))[
            "Momentum_Score"
        ]
        self.assertGreater(momentum[1], momentum[0])
        self.assertGreater(momentum[0], momentum[2])


class TestScoreInputs(unittest.TestCase):
    def test_bonds_etfs_and_first_filings_do_not_vote(self):
        """
        Only the company's own shares count, and a fund's first 13F lists what it already held.
        """
        stocks = pd.DataFrame(
            {
                "Ticker": ["ACME", "ACME", "FUND"],
                "Company": ["Acme Inc", "Acme Inc", "Index ETF"],
                "Industry": ["Software", "Software", "ETF"],
            },
            index=pd.Index(["000000101", "000000AB1", "000000202"], name="CUSIP"),
        )
        columns = ["Fund", "CUSIP", "Shares", "Delta_Shares", "Value_Num", "Portfolio_Pct"]
        rows = [
            ("Old", "000000101", 100, 50, 1000, 50.0),
            ("Old", "000000202", 100, 0, 1000, 50.0),
            ("Bonds", "000000AB1", 100, 50, 1000, 100.0),
            ("Debut", "000000101", 100, 100, 1000, 100.0),
        ]
        frame = pd.DataFrame(rows, columns=pd.Index(columns))
        frame["Delta_Value_Num"] = frame["Delta_Shares"] * 10
        frame["Ticker"] = frame["CUSIP"].map(stocks["Ticker"])
        frame["Company"] = "as filed"
        with patch("app.analysis.stocks.load_stocks", return_value=stocks):
            result = aggregate_stock_level(aggregate_quarter_by_fund(frame)).set_index("Ticker")

        acme = result.loc["ACME"]
        self.assertEqual((acme["Holder_Count"], acme["Buyer_Count"]), (3, 3))
        self.assertEqual((acme["Stock_Holder_Count"], acme["Stock_Buyer_Count"]), (2, 1))
        self.assertEqual(acme["Stock_Weight"], 150.0)
        self.assertTrue(pd.isna(score_core(result.reset_index())[1]))


if __name__ == "__main__":
    unittest.main()
