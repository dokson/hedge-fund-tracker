import io
import unittest
from unittest.mock import patch

import pandas as pd
from yfinance.exceptions import YFRateLimitError

from app import main


class TestViewNqFilingsRateLimit(unittest.TestCase):
    """
    The CLI filings view aborts cleanly when Yahoo rate-limits the price lookup.
    """

    def test_rate_limit_is_logged_and_nothing_is_printed(self):
        """
        A rate limit stops the view with an error log instead of a traceback or a gappy table.
        """
        today = main.eastern_today().strftime("%Y-%m-%d")
        nq = pd.DataFrame({"Fund": ["F"], "Ticker": ["AAA"], "Date": [today], "Delta": [1]})
        quarter = pd.DataFrame(
            {"Fund": ["F"], "Ticker": ["AAA"], "Delta_Shares": [5], "Avg_Price": [1.0]}
        )
        with (
            patch.object(main, "load_non_quarterly_data", return_value=nq),
            patch.object(main, "get_all_quarters", return_value=["2099Q1"]),
            patch.object(main, "get_quarter_data", return_value=quarter),
            patch.object(main, "aggregate_quarter_by_fund", side_effect=lambda df: df),
            patch.object(main.YFinance, "get_stocks_info", side_effect=YFRateLimitError()),
            patch.object(main, "print_dataframe") as mock_print,
            self.assertLogs("app.main", level="ERROR") as cm,
        ):
            main.run_view_nq_filings()

        mock_print.assert_not_called()
        self.assertTrue(any("rate limit" in line.lower() for line in cm.output))


class TestCliPrices(unittest.TestCase):
    def test_abbreviated_filing_price_contributes_to_variation(self):
        """
        Four-digit prices in the saved schedule still have a calculable return.
        """
        nq = pd.DataFrame(
            {"Fund": ["F"], "Ticker": ["AAA"], "Date": ["2026-03-03"], "Avg_Price": ["1.2K"]}
        )
        quarter = pd.DataFrame({"Fund": ["F"], "Ticker": ["AAA"], "Delta_Shares": [5]})
        with (
            patch.object(main, "eastern_today", return_value=pd.Timestamp("2026-03-10")),
            patch.object(main, "load_non_quarterly_data", return_value=nq),
            patch("app.analysis.non_quarterly.filings_by_quarter", return_value={}),
            patch.object(main, "get_all_quarters", return_value=["2025Q4"]),
            patch.object(main, "get_quarter_data", return_value=quarter),
            patch.object(main, "aggregate_quarter_by_fund", side_effect=lambda df: df),
            patch.object(main.YFinance, "get_stocks_info", return_value={"AAA": {"price": 1500}}),
            patch.object(main, "print_dataframe") as table,
        ):
            main.run_view_nq_filings()
        row = table.call_args.args[0].iloc[0]
        self.assertEqual(row["Avg_Price"], 1200)
        self.assertEqual(row["Price_Var%"], 25)

    def test_a_closed_position_does_not_count_as_a_holder(self):
        """
        A fund that sold its last share is a seller but no longer a holder.
        """
        frame = pd.DataFrame(
            {
                "Company": ["A", "A"],
                "Value": [100, 0],
                "Delta_Value": [10, -20],
                "Portfolio_Pct": [1, 0],
                "Delta": ["+10%", "CLOSE"],
            }
        )
        with (
            patch.object(main, "select_quarter", return_value="2025Q4"),
            patch("builtins.input", return_value="A"),
            patch.object(main, "stock_analysis", return_value=frame),
            patch.object(main, "print_dataframe"),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            main.run_stock_analysis()
        self.assertIn("HOLDERS: 1", output.getvalue())

    def test_upside_uses_both_formatted_prices(self):
        """
        A formatted dollar quote supports an upside estimate unless the quote is zero.
        """
        model = {"Client": lambda model: object(), "ID": "m", "Description": "Model"}
        with (
            patch.object(main, "select_ai_model", return_value=model),
            patch("builtins.input", return_value="A"),
            patch.object(main, "get_last_quarter", return_value="2025Q4"),
            patch.object(main, "get_most_recent_quarter", return_value="2025Q4"),
            patch.object(main, "AnalystAgent") as agent,
        ):
            for current, expected in (("$1,000.00", "+25%"), ("$0.00", "")):
                with (
                    self.subTest(current=current),
                    patch("sys.stdout", new_callable=io.StringIO) as output,
                ):
                    agent.return_value.run_stock_due_diligence.return_value = {
                        "current_price": current,
                        "investment_thesis": {"price_target": "$1,250.00"},
                    }
                    main.run_ai_due_diligence()
                    line = output.getvalue().splitlines()[-1]
                    self.assertIn("1250", line.replace(",", ""))
                    self.assertEqual("%" in line, bool(expected))
                    if expected:
                        self.assertIn(expected, line)


class TestAiAnalystRateLimit(unittest.TestCase):
    """
    The CLI AI analyst reports a Yahoo rate limit instead of an unexpected error.
    """

    def test_rate_limit_is_logged_readably(self):
        """
        A rate-limited ranking logs the rate limit and prints nothing.
        """
        model = {"Client": lambda model: object(), "ID": "m", "Description": "Model"}
        with (
            patch.object(main, "select_ai_model", return_value=model),
            patch.object(main, "get_last_quarter", return_value="2099Q1"),
            patch.object(main, "AnalystAgent") as mock_agent,
            patch.object(main, "print_dataframe") as mock_print,
            patch.object(main, "print_centered"),
            self.assertLogs("app.main", level="ERROR") as cm,
        ):
            mock_agent.return_value.generate_scored_list.side_effect = YFRateLimitError()
            main.run_ai_analyst()

        mock_print.assert_not_called()
        self.assertTrue(any("rate limit" in line.lower() for line in cm.output))
        self.assertFalse(any("unexpected" in line.lower() for line in cm.output))


if __name__ == "__main__":
    unittest.main()
