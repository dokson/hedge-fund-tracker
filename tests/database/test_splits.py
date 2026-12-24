import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.database import SPLITS_FILE
from app.database.splits import add_split_factors, load_split_factors, save_split_factors


class TestSplitsRegistry(unittest.TestCase):
    def test_loads_factors_grouped_by_quarter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, SPLITS_FILE).write_text(
                "Quarter,CUSIP,Ticker,Factor\n"
                "2025Q4,64110L106,NFLX,10.0\n"
                "2025Q4,81762P102,NOW,5.0\n"
                "2026Q2,146869102,CVNA,5.0\n",
                encoding="utf-8",
            )

            with patch("app.database.DB_FOLDER", folder):
                factors = load_split_factors()

        self.assertEqual(
            factors,
            {
                "2025Q4": {"64110L106": 10.0, "81762P102": 5.0},
                "2026Q2": {"146869102": 5.0},
            },
        )

    def test_returns_empty_when_the_registry_is_absent(self):
        with tempfile.TemporaryDirectory() as folder, patch("app.database.DB_FOLDER", folder):
            self.assertEqual(load_split_factors(), {})

    def test_saved_registry_round_trips(self):
        rows = [
            {
                "Quarter": "2026Q2",
                "Date": "2026-05-08",
                "CUSIP": "146869102",
                "Ticker": "CVNA",
                "Factor": 5.0,
            },
            {
                "Quarter": "2025Q4",
                "Date": "2025-11-17",
                "CUSIP": "64110L106",
                "Ticker": "NFLX",
                "Factor": 10.0,
            },
        ]

        with tempfile.TemporaryDirectory() as folder, patch("app.database.DB_FOLDER", folder):
            save_split_factors(rows)
            self.assertEqual(
                load_split_factors(),
                {"2025Q4": {"64110L106": 10.0}, "2026Q2": {"146869102": 5.0}},
            )
            saved = Path(folder, SPLITS_FILE).read_text(encoding="utf-8")

        # Chronological order keeps the committed file's diffs append-only.
        self.assertLess(saved.index("NFLX"), saved.index("CVNA"))
        # The ex-date travels with the factor, and is what tells a provider row
        # from one inferred by holder agreement, which carries none.
        self.assertIn('"Quarter","Date","CUSIP","Ticker","Factor"', saved)
        self.assertIn("2025-11-17", saved)


class TestIncrementalSave(unittest.TestCase):
    EXISTING = (
        "Quarter,Date,CUSIP,Ticker,Factor\n"
        "2025Q4,2025-11-17,64110L106,NFLX,10.0\n"
        "2026Q1,2026-03-23,861896108,SNEX,1.5\n"
    )

    def test_incremental_scans_never_replace_an_unreadable_registry(self):
        """
        Neither a fund scan nor a quarter scan can discard unreadable historical splits.
        """
        row = {"Quarter": "2026Q2", "CUSIP": "946760105", "Ticker": "CLMB", "Factor": 4.0}
        with tempfile.TemporaryDirectory() as folder, patch("app.database.DB_FOLDER", folder):
            path = Path(folder, SPLITS_FILE)
            for partial in (True, False):
                with self.subTest(partial=partial):
                    path.write_text(self.EXISTING + '"unfinished', encoding="utf-8", newline="\n")
                    original = path.read_bytes()
                    with self.assertRaises(pd.errors.ParserError):
                        if partial:
                            add_split_factors([row])
                        else:
                            save_split_factors([row], replacing=["2026Q2"])
                    self.assertEqual(path.read_bytes(), original)

    def test_partial_scan_keeps_the_rest_of_its_quarter(self):
        """
        A scan of one fund's securities updates those rows and drops none it did not look at.
        """
        fresh = [
            {
                "Quarter": "2026Q1",
                "Date": "2026-02-02",
                "CUSIP": "946760105",
                "Ticker": "CLMB",
                "Factor": 4.0,
            },
            {
                "Quarter": "2025Q4",
                "Date": "2025-11-17",
                "CUSIP": "64110L106",
                "Ticker": "NFLX",
                "Factor": 5.0,
            },
        ]
        with tempfile.TemporaryDirectory() as folder, patch("app.database.DB_FOLDER", folder):
            Path(folder, SPLITS_FILE).write_text(self.EXISTING, encoding="utf-8")
            add_split_factors(fresh)
            self.assertEqual(
                load_split_factors(),
                {
                    "2025Q4": {"64110L106": 5.0},
                    "2026Q1": {"861896108": 1.5, "946760105": 4.0},
                },
            )

    def test_rescan_replaces_only_the_named_quarter(self):
        """
        Other quarters survive even when a rescan removes every split in its quarter.
        """
        fresh = [
            {
                "Quarter": "2026Q1",
                "Date": "2026-02-02",
                "CUSIP": "946760105",
                "Ticker": "CLMB",
                "Factor": 4.0,
            }
        ]

        cases = (
            (fresh, {"2025Q4": {"64110L106": 10.0}, "2026Q1": {"946760105": 4.0}}),
            ([], {"2025Q4": {"64110L106": 10.0}}),
        )
        with tempfile.TemporaryDirectory() as folder, patch("app.database.DB_FOLDER", folder):
            for rows, expected in cases:
                with self.subTest(rows=rows):
                    Path(folder, SPLITS_FILE).write_text(self.EXISTING, encoding="utf-8")
                    save_split_factors(rows, replacing=["2026Q1"])
                    self.assertEqual(load_split_factors(), expected)

    def test_saving_without_replacing_rewrites_the_whole_registry(self):
        fresh = [
            {
                "Quarter": "2026Q2",
                "Date": "2026-05-08",
                "CUSIP": "146869102",
                "Ticker": "CVNA",
                "Factor": 5.0,
            }
        ]

        with tempfile.TemporaryDirectory() as folder:
            Path(folder, SPLITS_FILE).write_text(self.EXISTING, encoding="utf-8")
            with patch("app.database.DB_FOLDER", folder):
                save_split_factors(fresh)
                factors = load_split_factors()

        self.assertEqual(factors, {"2026Q2": {"146869102": 5.0}})


if __name__ == "__main__":
    unittest.main()
