import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import urlparse

from app.scraper.amendments import consolidate_period
from app.scraper.sec_scraper import _FilingRequestError, _ListingError
from scripts.regenerate_reports import (
    build_comparison_pairs,
    collect_filings_until_floor,
    fetch_fund_filings,
    regenerate_fund,
)


def _filing(reference_date: str, label: str = "", published: str | None = None) -> dict:
    """
    Builds a minimal filing dict as produced by the scraper.
    """
    return {
        "reference_date": reference_date,
        "date": published or reference_date,
        "label": label,
        "xml_content": b"<mock/>",
    }


class TestCollectFilingsUntilFloor(unittest.TestCase):
    def test_late_published_old_periods_do_not_stop_the_walk(self):
        """
        A fund can publish filings for old periods late (in a batch), placing
        them between recent quarters in EDGAR's publication-ordered list. The
        walk must continue past them: only a publication date older than the
        floor proves no further useful filing exists.
        """
        listing = iter(
            [
                _filing("2025-06-30", "q2", published="2025-07-29"),
                _filing("2024-09-30", "old", published="2025-05-12"),
                _filing("2024-06-30", "old", published="2025-05-12"),
                _filing("2024-03-31", "old", published="2025-05-12"),
                _filing("2025-03-31", "q1", published="2025-05-09"),
                _filing("2024-12-31", "q4", published="2025-02-12"),
            ]
        )

        collected = collect_filings_until_floor(listing)

        labels = [f["label"] for f in collected]
        self.assertIn("q1", labels)
        self.assertIn("q4", labels)

    def test_walk_stops_after_publication_before_floor(self):
        """
        Once a filing was published before the floor, no later-listed filing
        can refer to a tracked period: the walk stops without consuming more.
        """
        consumed: list[str] = []

        def listing():
            for filing in [
                _filing("2025-03-31", "q1", published="2025-05-09"),
                _filing("2024-09-30", "pre-floor", published="2024-11-12"),
                _filing("2024-06-30", "beyond", published="2024-08-12"),
            ]:
                consumed.append(filing["label"])
                yield filing

        collect_filings_until_floor(listing())

        self.assertNotIn("beyond", consumed)


class TestFetchFundFilings(unittest.TestCase):
    @patch("app.scraper.sec_scraper._get_request")
    def test_failed_filing_download_aborts_instead_of_dropping_the_period(self, mock_get):
        """
        A filing EDGAR fails to serve must fail the fund: skipping it silently
        compared the next quarter against the one two quarters back.
        """
        listing = MagicMock()
        listing.json.return_value = {
            "filings": {
                "recent": {
                    "accessionNumber": ["0000000001-26-000001"],
                    "form": ["13F-HR"],
                    "filingDate": ["2026-05-14"],
                    "acceptanceDateTime": ["2026-05-14T09:00:00.000Z"],
                    "reportDate": ["2026-03-31"],
                }
            }
        }
        mock_get.side_effect = lambda url, **_: (
            listing if urlparse(url).hostname == "data.sec.gov" else None
        )

        with self.assertRaises(_FilingRequestError):
            fetch_fund_filings("0000000001")

    @patch("app.scraper.sec_scraper._get_request", return_value=None)
    def test_failed_listing_fails_the_fund_instead_of_regenerating_nothing(self, _mock_get):
        """
        A filing list EDGAR does not serve must fail the fund, not pass as a fund without
        filings (zero quarters regenerated, reported as success).
        """
        with self.assertRaises(_ListingError):
            fetch_fund_filings("0000000001")


class TestBuildComparisonPairs(unittest.TestCase):
    def test_consecutive_quarters_paired(self):
        """
        Each regenerated quarter is compared against the immediately
        preceding one when available.
        """
        filings = consolidate_period(
            [
                _filing("2025-12-31", "amendment"),
                _filing("2026-03-31"),
                _filing("2025-12-31", "original"),
                _filing("2025-09-30"),
            ]
        )

        pairs = build_comparison_pairs(filings, "2025-09-30")

        self.assertEqual(len(pairs), 3)
        self.assertEqual(pairs[0][0]["reference_date"], "2026-03-31")
        self.assertEqual(pairs[0][1]["reference_date"], "2025-12-31")
        self.assertEqual(pairs[0][1]["label"], "amendment")
        self.assertEqual(pairs[1][1]["reference_date"], "2025-09-30")
        self.assertIsNone(pairs[2][1])

    def test_gap_falls_back_to_two_quarters_back(self):
        """
        When a fund skipped a quarter, the comparison falls back to the
        filing from two quarters earlier, mirroring the updater.
        """
        filings = consolidate_period([_filing("2026-03-31"), _filing("2025-09-30")])

        pairs = build_comparison_pairs(filings, "2026-03-31")

        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0][1]["reference_date"], "2025-09-30")

    def test_older_filings_used_as_previous_but_not_regenerated(self):
        """
        Filings older than the floor are not regenerated themselves but still
        serve as the previous side of newer comparisons.
        """
        filings = consolidate_period([_filing("2025-03-31"), _filing("2024-12-31")])

        pairs = build_comparison_pairs(filings, "2025-03-31")

        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0][0]["reference_date"], "2025-03-31")
        self.assertEqual(pairs[0][1]["reference_date"], "2024-12-31")


class TestRegenerateFundAppliesFilingCorrections(unittest.TestCase):
    @patch("scripts.regenerate_reports.save_comparison")
    @patch("scripts.regenerate_reports.generate_comparison")
    @patch("scripts.regenerate_reports.xml_to_dataframe_13f")
    @patch("scripts.regenerate_reports.load_split_factors", return_value={})
    @patch("scripts.regenerate_reports.corrections_for")
    @patch("scripts.regenerate_reports.fetch_fund_filings")
    def test_each_filing_is_parsed_with_its_own_corrections(
        self, mock_fetch, mock_corrections, _mock_registry, mock_xml, _mock_cmp, _mock_save
    ):
        """
        Both the current and the previous filing get the corrections of their quarter.
        """
        mock_fetch.return_value = [_filing("2026-03-31"), _filing("2025-12-31")]
        mock_corrections.side_effect = lambda fund, quarter: {("X", fund): quarter}

        regenerate_fund({"CIK": "0000000001", "Fund": "Tester"})

        passed = [call.kwargs.get("corrections") for call in mock_xml.call_args_list]
        self.assertIn({("X", "Tester"): "2026Q1"}, passed)
        self.assertIn({("X", "Tester"): "2025Q4"}, passed)


class TestRegenerateFundAppliesSplits(unittest.TestCase):
    @patch("scripts.regenerate_reports.save_comparison")
    @patch("scripts.regenerate_reports.generate_comparison")
    @patch("scripts.regenerate_reports.xml_to_dataframe_13f")
    @patch("scripts.regenerate_reports.load_split_factors")
    @patch("scripts.regenerate_reports.fetch_fund_filings")
    def test_split_factors_follow_the_compared_periods(
        self, mock_fetch, mock_registry, mock_xml, mock_comparison, _mock_save
    ):
        """
        A comparison uses only splits since its baseline, compounding them
        across a skipped quarter instead of ignoring the earlier factor.
        """
        cases = (
            (
                ["2026-06-30", "2026-03-31", "2025-12-31"],
                {"2026Q2": {"146869102": 5.0}, "2025Q4": {"64110L106": 10.0}},
                [{"146869102": 5.0}, {}],
            ),
            (
                ["2026-06-30", "2025-12-31"],
                {"2026Q1": {"64110L106": 2.0}, "2026Q2": {"64110L106": 3.0}},
                [{"64110L106": 6.0}],
            ),
        )
        for dates, registry, expected in cases:
            with self.subTest(dates=dates):
                mock_fetch.return_value = [_filing(date) for date in dates]
                mock_registry.return_value = registry
                mock_comparison.reset_mock()

                regenerate_fund({"CIK": "0000000001", "Fund": "Tester"})

                applied = [call.args[2] for call in mock_comparison.call_args_list]
                for factors in expected:
                    self.assertIn(factors, applied)


if __name__ == "__main__":
    unittest.main()
