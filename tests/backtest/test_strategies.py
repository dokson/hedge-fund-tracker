import unittest

import numpy as np
import pandas as pd

from app.backtest.strategies import select_screen, strategy_by_id


def _frame() -> pd.DataFrame:
    """
    Build a small stock-level analysis frame exercising every ranking column.
    """
    return pd.DataFrame(
        [
            # Ticker  Holder Avg%  Max%  NetBuy NewHold Delta   Total_Delta_Value
            ("AAA", 20, 10.0, 40.0, 8, 2, 30.0, 100.0),
            ("BBB", 16, 5.0, 20.0, 12, 9, 5.0, 50.0),
            ("CCC", 10, 8.0, 60.0, 1, 1, np.inf, 200.0),  # all-new -> infinite delta
            ("DDD", 18, 3.0, 15.0, -4, 0, -25.0, -300.0),  # biggest dollar decrease
            ("EEE", 14, 6.0, 25.0, 3, 1, -50.0, -50.0),  # smaller dollar decrease
        ],
        columns=[
            "Ticker",
            "Holder_Count",
            "Avg_Portfolio_Pct",
            "Max_Portfolio_Pct",
            "Net_Buyers",
            "New_Holder_Count",
            "Delta",
            "Total_Delta_Value",
        ],
    )


class TestStrategies(unittest.TestCase):
    """
    Tests for per-strategy screen selection.
    """

    def test_strategy_filters_and_ranking(self):
        frame = _frame()
        for strategy, threshold, top_n, expected in (
            ("consensus", 1, 2, ["BBB", "AAA"]),  # Highest net buyers, capped
            ("increasing", 15, 10, ["AAA", "BBB"]),  # Positive percentage changes
            ("decreasing", 15, 10, ["DDD", "EEE"]),  # Largest dollar cuts, no holder floor
            ("avg_portfolio", 15, 30, ["AAA", "BBB", "DDD"]),  # Largest average weights
        ):
            with self.subTest(strategy=strategy):
                screen = select_screen(
                    frame, strategy_by_id(strategy), threshold=threshold, top_n=top_n
                )
                self.assertEqual(list(screen["Ticker"]), expected)


if __name__ == "__main__":
    unittest.main()
