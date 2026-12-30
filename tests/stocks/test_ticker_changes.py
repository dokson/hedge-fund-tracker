import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from app.database import load_stocks
from app.scraper.delistings import MovedTicker
from app.stocks.ticker_changes import (
    apply_ticker_changes,
    company_names_match,
    detect_applicable_ticker_changes,
    detect_stale_tickers,
)

_MODULE = "app.stocks.ticker_changes"


def _stocks_df(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    """
    Builds a stocks.csv-shaped DataFrame (indexed by CUSIP) from
    (cusip, ticker, company) tuples.
    """
    df = pd.DataFrame(rows, columns=["CUSIP", "Ticker", "Company"]).assign(Industry="Biotechnology")
    return df.set_index("CUSIP")


@patch(f"{_MODULE}.fetch_charted_symbols", new=lambda: {"NKX": None, "AJNMY": None})
@patch(f"{_MODULE}.OpenFIGI")
@patch(f"{_MODULE}.load_stocks")
class TestDetectStaleTickers(unittest.TestCase):
    """
    Tests the full-database reconciliation against OpenFIGI: rows whose CUSIP
    now maps to a different US symbol for the same company are candidates;
    reused CUSIPs (different company) and cosmetic differences are not.
    """

    def test_reports_same_company_with_new_symbol(self, mock_load, mock_figi):
        """
        A CUSIP mapping to a new symbol with a matching company name is a
        candidate carrying both tickers.
        """
        mock_load.return_value = _stocks_df([("C1", "OLD1", "Northwind Maritime Group Ltd")])
        mock_figi.map_cusips.return_value = {
            "C1": {"ticker": "NEW1", "name": "NORTHWIND MARITIME GROUP LTD"}
        }

        result = detect_stale_tickers()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(
            result["candidates"][0],
            {
                "cusip": "C1",
                "oldTicker": "OLD1",
                "newTicker": "NEW1",
                "company": "Northwind Maritime Group Ltd",
                "figiName": "NORTHWIND MARITIME GROUP LTD",
            },
        )

    def test_ignores_reused_cusip_with_different_company(self, mock_load, mock_figi):
        """
        A CUSIP whose FIGI record names an unrelated company is not a
        candidate (identity not confirmed).
        """
        mock_load.return_value = _stocks_df([("C1", "OLD1", "Orbital Rocket Technologies Corp")])
        mock_figi.map_cusips.return_value = {
            "C1": {"ticker": "NEW1", "name": "Thematic New Issue ETF"}
        }

        result = detect_stale_tickers()

        self.assertEqual(result["candidates"], [])

    def test_ignores_cosmetic_symbol_differences(self, mock_load, mock_figi):
        """
        Bond descriptors, share-class separators, X-wrapped fund aliases
        and the W/WS warrant and R/RT right suffixes do not identify a different security.
        """
        cases = (
            (("TKR", "TKR 2.5 03/01/27", "Northwind Maritime Group Ltd"), ("STEM.A", "STEM/A")),
            (("ABC", "XABCX", "Nuveen Example Municipal Fund"), ("DEFWS", "DEFW")),
            (("GHI", "XGHIX", "Nuveen Example Income Fund"), ("ACMERT", "ACME-R")),
        )
        for (tracked, listed, company), (acme, acme_listing) in cases:
            with self.subTest(tracked=tracked, acme=acme):
                mock_load.return_value = _stocks_df(
                    [("C1", tracked, company), ("C2", acme, "Acme Logistics Inc")]
                )
                mock_figi.map_cusips.return_value = {
                    "C1": {"ticker": listed, "name": company.upper()},
                    "C2": {"ticker": acme_listing, "name": "ACME LOGISTICS INC"},
                }
                self.assertEqual(detect_stale_tickers()["candidates"], [])

    def test_a_symbol_that_does_not_trade_never_replaces_one_that_does(self, mock_load, mock_figi):
        """
        OpenFIGI answers a fund's net asset value symbol, or the one of a replaced receipt. A
        stock whose own symbol is gone still takes the new one.
        """
        name = "Northwind Maritime Group Ltd"
        for tracked, listed, proposed in (
            ("NKX", "XNCMX", []),
            ("AJNMY", "AJINY", []),
            ("CPAC", "CPACY", ["CPACY"]),
        ):
            with self.subTest(tracked=tracked):
                mock_load.return_value = _stocks_df([("C1", tracked, name)])
                mock_figi.map_cusips.return_value = {"C1": {"ticker": listed, "name": name}}
                found = [c["newTicker"] for c in detect_stale_tickers()["candidates"]]
                self.assertEqual(found, proposed)

    def test_ignores_unresolved_cusips(self, mock_load, mock_figi):
        """
        CUSIPs OpenFIGI cannot resolve are counted but never candidates.
        """
        mock_load.return_value = _stocks_df([("C1", "OLD1", "Northwind Maritime Group Ltd")])
        mock_figi.map_cusips.return_value = {}

        result = detect_stale_tickers()

        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["resolved"], 0)
        self.assertEqual(result["candidates"], [])

    def test_a_deleted_line_is_no_new_symbol(self, mock_load, mock_figi):
        """
        OpenFIGI answers a placeholder for a security that no longer trades.
        """
        mock_load.return_value = _stocks_df([("G39637205", "GOGL", "Golden Ocean Group Ltd")])
        mock_figi.map_cusips.return_value = {
            "G39637205": {"ticker": "2663476D", "name": "GOLDEN OCEAN GROUP LTD"}
        }

        self.assertEqual(detect_stale_tickers()["candidates"], [])


class TestCompanyNamesMatch(unittest.TestCase):
    """
    Tests the company-name similarity guard used to reject ticker collisions:
    a NASDAQ symbol change whose company is unrelated to the tracked one.
    """

    def test_same_company_matches(self):
        """
        The exact same name matches, and so does the NASDAQ name with a
        share-class suffix appended to the tracked base name.
        """
        cases = [
            ("Co One", "Co One"),
            (
                "Northwind Maritime Group Ltd",
                "Northwind Maritime Group Ltd Class A Ordinary Shares",
            ),
        ]
        for tracked, listed in cases:
            with self.subTest(tracked=tracked, listed=listed):
                self.assertTrue(company_names_match(tracked, listed))

    def test_unverifiable_or_unrelated_names_do_not_match(self):
        """
        Unrelated companies sharing a ticker, a single distinctive token plus
        generic suffixes, and a blank name on either side never match.
        """
        cases = [
            ("Orbital Rocket Technologies Corp", "Thematic New Issue ETF"),
            ("Acme Inc", "Acme Hospitality Trust Inc"),
            ("", "Co One"),
            ("Co One", ""),
        ]
        for tracked, listed in cases:
            with self.subTest(tracked=tracked, listed=listed):
                self.assertFalse(company_names_match(tracked, listed))


@patch(f"{_MODULE}.find_moved_tickers", new=lambda: [])
@patch(f"{_MODULE}.OpenFIGI")
class TestDetectApplicableTickerChanges(unittest.TestCase):
    """
    Tests the detection step: NASDAQ symbol changes filtered down to those whose
    old symbol is actually tracked in stocks.csv, then verified via OpenFIGI
    (CUSIP identity) with the company-name guard as fallback.

    The class-level OpenFIGI mock is passed as each test's last argument;
    tests configure ``get_ticker`` per scenario (None = FIGI unavailable).
    """

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_returns_only_changes_present_in_stocks(self, mock_nasdaq, mock_stocks, mock_figi):
        """
        Only NASDAQ changes whose oldSymbol resolves to tracked CUSIPs are
        returned; the total reflects every fetched change.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "Co One"},
            {"oldSymbol": "OLD2", "newSymbol": "NEW2", "companyName": "Co Two"},
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Co One")])

        result = detect_applicable_ticker_changes()

        self.assertEqual(result["total_changes"], 2)
        self.assertEqual(len(result["applicable"]), 1)
        self.assertEqual(result["applicable"][0]["oldSymbol"], "OLD1")
        self.assertEqual(result["applicable"][0]["cusips"], ["C1"])

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_includes_stocks_that_moved_to_the_otc_market(
        self, mock_nasdaq, mock_stocks, mock_figi
    ):
        """
        NASDAQ's feed never reports a stock that left the exchange and trades on over the counter.
        """
        mock_figi.get_ticker.return_value = "CASIF"
        mock_nasdaq.get_symbol_changes.return_value = []
        mock_stocks.return_value = _stocks_df([("G1933S101", "CASI", "Casi Pharmaceuticals")])
        moved = [MovedTicker("CASI", "CASIF", "CASI Pharmaceuticals, Inc.")]

        with patch(f"{_MODULE}.find_moved_tickers", return_value=moved):
            result = detect_applicable_ticker_changes()

        self.assertEqual([c["newSymbol"] for c in result["applicable"]], ["CASIF"])

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_skips_changes_with_mismatched_company(self, mock_nasdaq, mock_stocks, mock_figi):
        """
        A ticker collision is excluded from applicable and reported as skipped:
        the names are unrelated AND the new symbol is already tracked under a
        different CUSIP, so the change would overwrite a distinct security.
        """
        mock_figi.get_ticker.return_value = "OLD1"
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "Thematic New Issue ETF"},
        ]
        mock_stocks.return_value = _stocks_df(
            [
                ("C1", "OLD1", "Orbital Rocket Technologies"),
                ("C2", "NEW1", "Thematic New Issue ETF"),
            ]
        )

        result = detect_applicable_ticker_changes()

        self.assertEqual(result["applicable"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["oldSymbol"], "OLD1")
        self.assertEqual(result["skipped"][0]["cusips"], ["C1"])
        self.assertEqual(result["skipped"][0]["trackedCompanies"], ["Orbital Rocket Technologies"])
        self.assertIn("already tracked", result["skipped"][0]["reason"])

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_accepts_rename_without_a_different_destination_cusip(
        self, mock_nasdaq, mock_stocks, mock_figi
    ):
        """
        A rebrand looks like a collision by name alone. An untracked destination
        or one already assigned to the same CUSIP is safe.
        """
        mock_figi.get_ticker.return_value = "OLD1"
        mock_nasdaq.get_symbol_changes.return_value = [
            {
                "oldSymbol": "OLD1",
                "newSymbol": "NEW1",
                "companyName": "Ridgeline Compute Holdings Inc",
            },
        ]
        original = ("C1", "OLD1", "Cutter Lane Capital Inc")
        for destination in ([], [("C1", "NEW1", original[2])]):
            with self.subTest(destination=destination):
                mock_stocks.return_value = _stocks_df([original, *destination])
                result = detect_applicable_ticker_changes()
                self.assertEqual(result["skipped"], [])
                self.assertEqual(len(result["applicable"]), 1)
                self.assertEqual(result["applicable"][0]["newSymbol"], "NEW1")

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_skips_changes_effective_long_ago(self, mock_nasdaq, mock_stocks, mock_figi):
        """
        A long-past change describes a previous occupant of the ticker: the feed
        keeps reporting it, but the symbol has since been reassigned to the
        security we track, so applying it would rename the wrong company.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {
                "oldSymbol": "OLD1",
                "newSymbol": "NEW1",
                "companyName": "Thematic New Issue ETF",
                "effective": "01/09/2020",
            },
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Orbital Rocket Technologies")])

        result = detect_applicable_ticker_changes()

        self.assertEqual(result["applicable"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertIn("effective", result["skipped"][0]["reason"])

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_accepts_changes_with_unparseable_or_absent_effective_date(
        self, mock_nasdaq, mock_stocks, mock_figi
    ):
        """
        A missing or malformed effective date must not silently drop a change:
        staleness is only asserted when the date actually parses.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {
                "oldSymbol": "OLD1",
                "newSymbol": "NEW1",
                "companyName": "Cutter Lane Capital Inc",
                "effective": "not-a-date",
            },
            {"oldSymbol": "OLD2", "newSymbol": "NEW2", "companyName": "Cutter Lane Capital Inc"},
        ]
        mock_stocks.return_value = _stocks_df(
            [("C1", "OLD1", "Cutter Lane Capital Inc"), ("C2", "OLD2", "Cutter Lane Capital Inc")]
        )

        result = detect_applicable_ticker_changes()

        self.assertEqual(result["skipped"], [])
        self.assertEqual(len(result["applicable"]), 2)

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_figi_confirmation_overrides_name_mismatch(self, mock_nasdaq, mock_stocks, mock_figi):
        """
        When OpenFIGI maps the tracked CUSIP to the NEW symbol, the change is
        applicable even if the company was renamed (names no longer match).
        """
        mock_figi.get_ticker.return_value = "NEW1"
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "Rebranded Ventures Inc"},
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Original Legacy Industries Inc")])

        result = detect_applicable_ticker_changes()

        self.assertEqual(len(result["applicable"]), 1)
        self.assertEqual(result["skipped"], [])

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_skips_when_figi_maps_cusip_elsewhere(self, mock_nasdaq, mock_stocks, mock_figi):
        """
        When OpenFIGI maps the tracked CUSIP to a third, unrelated symbol, the
        change is skipped even if the company names happen to match.
        """
        mock_figi.get_ticker.return_value = "OTHER"
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "Co One"},
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Co One")])

        result = detect_applicable_ticker_changes()

        self.assertEqual(result["applicable"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertIn("OpenFIGI", result["skipped"][0]["reason"])

    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_skips_nasdaq_placeholder_for_a_deleted_line(self, mock_nasdaq, mock_stocks, mock_figi):
        """
        NASDAQ renames a deleted line to a digits-plus-D placeholder (an ETF
        moved into another trust keeps its ticker under a new CUSIP): never a
        real ticker, so the change is skipped even though the names match.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {
                "oldSymbol": "TACK",
                "newSymbol": "2703355D",
                "companyName": "Fairlead Tactical Sector Fund",
            },
        ]
        mock_stocks.return_value = _stocks_df([("C1", "TACK", "Fairlead Tactical Sector Fund")])

        result = detect_applicable_ticker_changes()

        self.assertEqual(result["applicable"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertIn("placeholder", result["skipped"][0]["reason"])


@patch(f"{_MODULE}.find_moved_tickers", new=lambda: [])
@patch(f"{_MODULE}.OpenFIGI")
class TestApplyTickerChanges(unittest.TestCase):
    """
    Tests how ticker changes preserve issuer identity or reclassify a renamed company.

    The class-level OpenFIGI mock is passed as each test's last argument.
    """

    @patch(f"{_MODULE}.resolve_industry", return_value="Internet Content & Information")
    @patch(f"{_MODULE}.YFinance.get_company", return_value="PSQ Holdings Inc")
    @patch(f"{_MODULE}.Nasdaq.get_symbol_changes")
    def test_symbol_only_change_keeps_warrant_and_share_class_consistent(
        self, changes, yahoo, _industry, figi
    ):
        """
        A warrant's new ticker must not split its issuer into two names and industries.
        """
        figi.get_ticker.return_value = None
        changes.return_value = [
            {"oldSymbol": "PSQH.WS", "newSymbol": "PSQHW", "companyName": "PSQ Holdings Inc"}
        ]
        issuer = "Psq Holdings Inc"
        industry = "Software - Application"
        with TemporaryDirectory() as folder, patch("app.database.DB_FOLDER", folder):
            Path(folder, "stocks.csv").write_text(
                "CUSIP,Ticker,Company,Industry\n"
                f"693691107,PSQH,{issuer},{industry}\n"
                f"693691115,PSQH.WS,{issuer},{industry}\n",
                encoding="utf-8",
                newline="\n",
            )
            result = apply_ticker_changes()
            stocks = load_stocks()

        self.assertEqual(stocks["Ticker"].tolist(), ["PSQH", "PSQHW"])
        self.assertEqual(set(stocks["Company"]), {issuer})
        self.assertEqual(set(stocks["Industry"]), {industry})
        self.assertEqual(result["applied"][0]["companyName"], issuer)
        yahoo.assert_not_called()

    @patch(f"{_MODULE}.resolve_industry", return_value="")
    @patch(f"{_MODULE}.update_ticker")
    @patch(f"{_MODULE}.YFinance")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_applies_matching_change_with_yfinance_company(
        self, mock_nasdaq, mock_stocks, mock_yf, mock_update, _mock_industry, mock_figi
    ):
        """
        A matching change calls update_ticker with the YFinance-resolved company
        and reports it in the applied list.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "FRESH CO. Common Stock"},
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Stale Co")])
        mock_yf.get_company.return_value = "Fresh Co"

        result = apply_ticker_changes()

        mock_update.assert_called_once_with(
            "OLD1", "NEW1", new_company="Fresh Co", new_industry=None
        )
        self.assertEqual(
            result["applied"], [{"old": "OLD1", "new": "NEW1", "companyName": "Fresh Co"}]
        )
        self.assertIn("Applied 1 ticker change", result["message"])

    @patch(f"{_MODULE}.resolve_industry")
    @patch(f"{_MODULE}.update_ticker")
    @patch(f"{_MODULE}.YFinance")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_reclassifies_the_industry_after_a_rename(
        self, mock_nasdaq, mock_stocks, mock_yf, mock_update, mock_industry, mock_figi
    ):
        """
        A rename often follows a reverse merger, so the stored industry describes
        the old business and is re-resolved for the new one.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "FRESH CO. Common Stock"},
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Stale Co")])
        mock_yf.get_company.return_value = "Fresh Co"
        mock_industry.return_value = "Aerospace & Defense"

        apply_ticker_changes()

        mock_industry.assert_called_once_with("NEW1", "Fresh Co")
        mock_update.assert_called_once_with(
            "OLD1", "NEW1", new_company="Fresh Co", new_industry="Aerospace & Defense"
        )

    @patch(f"{_MODULE}.resolve_industry", return_value="ETF")
    @patch(f"{_MODULE}.update_ticker")
    @patch(f"{_MODULE}.YFinance")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_yahoo_naming_the_symbols_previous_occupant_is_ignored(
        self, mock_nasdaq, mock_stocks, mock_yf, mock_update, _mock_industry, mock_figi
    ):
        """
        Yahoo kept serving a delisted ETN under a reassigned symbol, which stored
        both its name and the ETF industry on an operating company.
        """
        mock_figi.get_ticker.return_value = None
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Before Ltd")])
        cases = (
            ("Nexpu Ltd. Class A Ordinary Shares", "DB Commodity Long ETN", "Nexpu Ltd"),
            (
                "Vivmark Residential Common Shares of Beneficial Interest",
                "AvalonBay Communities Inc",
                "Vivmark Residential",
            ),
        )
        for nasdaq_name, yahoo_name, expected in cases:
            with self.subTest(expected):
                mock_nasdaq.get_symbol_changes.return_value = [
                    {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": nasdaq_name}
                ]
                mock_yf.get_company.return_value = yahoo_name

                apply_ticker_changes()

                mock_update.assert_called_with(
                    "OLD1", "NEW1", new_company=expected, new_industry=None
                )

    @patch(f"{_MODULE}.resolve_industry", return_value="")
    @patch(f"{_MODULE}.update_ticker")
    @patch(f"{_MODULE}.YFinance")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_falls_back_to_nasdaq_company_when_yfinance_empty(
        self, mock_nasdaq, mock_stocks, mock_yf, mock_update, _mock_industry, mock_figi
    ):
        """
        For a real rename with no Yahoo company, NASDAQ supplies the new name.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "Nasdaq Co"},
        ]
        mock_stocks.return_value = _stocks_df([("C1", "OLD1", "Before Ltd")])
        mock_yf.get_company.return_value = None

        result = apply_ticker_changes()

        mock_update.assert_called_once_with(
            "OLD1", "NEW1", new_company="Nasdaq Co", new_industry=None
        )
        self.assertEqual(result["applied"][0]["companyName"], "Nasdaq Co")

    @patch(f"{_MODULE}.update_ticker")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_a_symbol_already_tracked_keeps_its_stored_name(
        self, mock_nasdaq, mock_stocks, mock_update, mock_figi
    ):
        """
        After a reverse split two CUSIPs end on one ticker, which must not carry two spellings.
        """
        mock_figi.get_ticker.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "BTAI", "newSymbol": "BTAIQ", "companyName": "BioXcel Therapeutics Inc"},
        ]
        mock_stocks.return_value = _stocks_df(
            [
                ("C1", "BTAI", "BioXcel Therapeutics Inc"),
                ("C2", "BTAIQ", "Bioxcel Therapeutics Inc"),
            ]
        )

        apply_ticker_changes()

        mock_update.assert_called_once_with(
            "BTAI", "BTAIQ", new_company="Bioxcel Therapeutics Inc", new_industry="Biotechnology"
        )

    @patch(f"{_MODULE}.resolve_industry", return_value="Shell Companies")
    @patch(f"{_MODULE}.update_ticker", return_value=1)
    @patch(f"{_MODULE}.YFinance")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_a_renamed_company_is_renamed_on_every_line(
        self, mock_nasdaq, mock_stocks, mock_yf, mock_update, _industry, mock_figi
    ):
        """
        Two SPAC names share most of their words, and a warrant's feed name ends in "Warrant".
        """
        mock_figi.get_ticker.return_value = None
        mock_yf.get_company.return_value = None
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "MBAV", "newSymbol": "VLOS", "companyName": "Velos Acquisition I Corp"},
            {
                "oldSymbol": "MBAVW",
                "newSymbol": "VLOSW",
                "companyName": "Velos Acquisition I Corp. Warrant",
            },
        ]
        mock_stocks.return_value = _stocks_df(
            [
                ("C1", "MBAV", "M3Brigade Acquisition V Corp"),
                ("C2", "MBAVW", "M3Brigade Acquisition V Corp"),
            ]
        )

        apply_ticker_changes()

        names = {call.args[1]: call.kwargs["new_company"] for call in mock_update.call_args_list}
        self.assertEqual(
            names, {"VLOS": "Velos Acquisition I Corp", "VLOSW": "Velos Acquisition I Corp"}
        )

        with self.subTest("one that cannot be written does not stop the other"):
            mock_update.side_effect = [OSError("locked"), 1]
            result = apply_ticker_changes()
            self.assertEqual([c["new"] for c in result["applied"]], ["VLOSW"])
            self.assertEqual([c["newSymbol"] for c in result["skipped"]], ["VLOS"])

    @patch(f"{_MODULE}.update_ticker")
    @patch(f"{_MODULE}.YFinance")
    @patch(f"{_MODULE}.load_stocks")
    @patch(f"{_MODULE}.Nasdaq")
    def test_does_not_apply_mismatched_company(
        self, mock_nasdaq, mock_stocks, _mock_yf, mock_update, mock_figi
    ):
        """
        A ticker collision is never applied: no update_ticker call, and the
        result reports the change as skipped.
        """
        mock_figi.get_ticker.return_value = "OLD1"
        mock_nasdaq.get_symbol_changes.return_value = [
            {"oldSymbol": "OLD1", "newSymbol": "NEW1", "companyName": "Thematic New Issue ETF"},
        ]
        mock_stocks.return_value = _stocks_df(
            [
                ("C1", "OLD1", "Orbital Rocket Technologies"),
                ("C2", "NEW1", "Thematic New Issue ETF"),
            ]
        )

        result = apply_ticker_changes()

        mock_update.assert_not_called()
        self.assertEqual(result["applied"], [])
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(result["skipped"][0]["oldSymbol"], "OLD1")
        self.assertIn("Skipped 1", result["message"])


if __name__ == "__main__":
    unittest.main()
