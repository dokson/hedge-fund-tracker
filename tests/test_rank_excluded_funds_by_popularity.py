import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from scripts import rank_excluded_funds_by_popularity as popularity


class TestPopularityWindow(unittest.TestCase):
    def test_ranking_uses_twelve_complete_calendar_months(self):
        """
        Exclude the current month and include each preceding month once, even across leap day.
        """
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(popularity, "DB_FOLDER", folder),
            patch.object(popularity, "datetime") as clock,
            patch.object(popularity, "score_row", return_value=(1, [])) as score,
            patch("sys.argv", ["rank"]),
        ):
            Path(folder, popularity.EXCLUDED_HEDGE_FUNDS_FILE).write_text(
                "Fund,Manager\nA,B\n", encoding="utf-8", newline="\n"
            )
            for today, start, end in (
                (datetime(2026, 12, 24, tzinfo=UTC), "20251201", "20261130"),
                (datetime(2024, 3, 5, tzinfo=UTC), "20230301", "20240229"),
            ):
                with self.subTest(today=today):
                    clock.now.return_value = today
                    popularity.main()
                    self.assertEqual(score.call_args.args[1:], (start, end))
