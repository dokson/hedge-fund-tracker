import unittest
from unittest.mock import patch

import pandas as pd

from app.analysis.non_quarterly import (
    _normalize_to_listed_units,
    get_non_quarterly_filings_dataframe,
    update_quarter_with_nq_filings,
)
from app.utils.strings import format_value

FUND_CIK = "0001111111"
DENOMINATION = "Example Capital Management"


def _schedule_df(owner, owner_cik, issuer_cik="0009999999", shares=1000, cusip="CUSIP0001"):
    """
    Builds a minimal schedule-filing DataFrame as produced by the XML processor.
    """
    return pd.DataFrame(
        [
            {
                "Company": "Target Co",
                "CUSIP": cusip,
                "CIK": issuer_cik,
                "Shares": shares,
                "Owner_CIK": owner_cik,
                "Owner": owner,
                "Date": pd.Timestamp("2026-05-04"),
            }
        ]
    )


def _resolve_ticker(df):
    """
    Deterministic stand-in for TickerResolver: one ticker per CUSIP.
    """
    df["Ticker"] = df["CUSIP"].str.replace("CUSIP", "TICK", regex=False)
    return df


@patch("app.analysis.non_quarterly.open_issue")
@patch("app.analysis.non_quarterly.PriceFetcher.get_avg_price", return_value=10.0)
@patch(
    "app.stocks.ticker_resolver.TickerResolver.resolve_ticker",
    side_effect=_resolve_ticker,
)
@patch("app.analysis.non_quarterly.xml_to_dataframe_schedule")
class TestGetNonQuarterlyFilingsDataframe(unittest.TestCase):
    @staticmethod
    def _filing(date="2026-05-05", accepted="2026-05-05 10:00:00"):
        """
        Builds a raw filing dict as returned by the scraper.
        """
        return {
            "type": "SCHEDULE",
            "date": date,
            "accepted_on": accepted,
            "xml_content": b"<mock/>",
        }

    def test_fund_matches_by_case_insensitive_denomination_or_owner_cik(
        self, mock_xml, _mock_resolve, _mock_price, mock_issue
    ):
        for owner, cik in (
            (DENOMINATION.upper(), "0002222222"),
            ("Some Other Legal Name", FUND_CIK),
        ):
            with self.subTest(owner=owner, cik=cik):
                mock_xml.return_value = _schedule_df(owner, cik)
                result = get_non_quarterly_filings_dataframe(
                    [self._filing()], DENOMINATION, FUND_CIK
                )
                assert result is not None
                self.assertEqual(len(result), 1)
                self.assertEqual(result.iloc[0]["Shares"], 1000)
                self.assertEqual(result.iloc[0]["Value"], format_value(10000))
                mock_issue.assert_not_called()

    def test_no_match_opens_issue_and_returns_none(
        self, mock_xml, _mock_resolve, _mock_price, mock_issue
    ):
        """
        When neither denomination nor CIK matches, a GitHub issue is opened
        and no DataFrame is returned.
        """
        mock_xml.return_value = _schedule_df("Some Other Legal Name", "0003333333")

        result = get_non_quarterly_filings_dataframe([self._filing()], DENOMINATION, FUND_CIK)

        self.assertIsNone(result)
        mock_issue.assert_called_once()

    def test_issuer_self_reference_is_skipped_without_issue(
        self, mock_xml, _mock_resolve, _mock_price, mock_issue
    ):
        """
        A filing about the fund's own shares (issuer CIK == fund CIK) is
        irrelevant: skipped silently, no GitHub issue.
        """
        mock_xml.return_value = _schedule_df(DENOMINATION, FUND_CIK, issuer_cik=FUND_CIK)

        result = get_non_quarterly_filings_dataframe([self._filing()], DENOMINATION, FUND_CIK)

        self.assertIsNone(result)
        mock_issue.assert_not_called()

    def test_amendments_deduplicated_by_acceptance_time(
        self, mock_xml, _mock_resolve, _mock_price, mock_issue
    ):
        """
        Two filings for the same Ticker and event Date keep only the most
        recently accepted one (amendment wins).
        """
        original = _schedule_df(DENOMINATION, FUND_CIK, shares=1000)
        amendment = _schedule_df(DENOMINATION, FUND_CIK, shares=750)
        mock_xml.side_effect = [original, amendment]

        result = get_non_quarterly_filings_dataframe(
            [
                self._filing(accepted="2026-05-05 10:00:00"),
                self._filing(accepted="2026-05-06 09:00:00"),
            ],
            DENOMINATION,
            FUND_CIK,
        )

        assert result is not None
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["Shares"], 750)
        mock_issue.assert_not_called()

    def test_unresolved_tickers_on_the_same_date_are_not_collapsed(
        self, mock_xml, mock_resolve, _mock_price, mock_issue
    ):
        """
        Two filings for different CUSIPs whose tickers cannot be resolved stay
        two rows instead of collapsing on the missing ticker.
        """
        mock_resolve.side_effect = lambda df: df.assign(Ticker=None)
        mock_xml.side_effect = [
            _schedule_df(DENOMINATION, FUND_CIK, cusip="CUSIP0001"),
            _schedule_df(DENOMINATION, FUND_CIK, cusip="CUSIP0002"),
        ]

        result = get_non_quarterly_filings_dataframe(
            [self._filing(), self._filing()], DENOMINATION, FUND_CIK
        )

        assert result is not None
        self.assertEqual(sorted(result["CUSIP"]), ["CUSIP0001", "CUSIP0002"])


@patch("app.stocks.ticker_resolver.TickerResolver.get_libraries", return_value=[])
@patch("app.stocks.ticker_resolver.FMP.get_cusip", return_value=None)
@patch(
    "app.stocks.ticker_resolver.load_stocks",
    return_value=pd.DataFrame(
        {"CUSIP": ["CUSIP0001"], "Ticker": ["TICK"], "Company": ["Target Co"]}
    ).set_index("CUSIP"),
)
@patch("app.stocks.ticker_resolver.open_issue")
class TestForm4Resolution(unittest.TestCase):
    FORM = {
        "type": "4",
        "date": "2026-05-05",
        "accepted_on": "2026-05-05 10:00:00",
        "xml_content": b"""
            <ownershipDocument>
              <issuer><issuerName>Acme</issuerName><issuerTradingSymbol>ACME</issuerTradingSymbol>
                <issuerCik>0009999999</issuerCik></issuer>
              <periodOfReport>2026-05-04</periodOfReport>
              <nonDerivativeTable><nonDerivativeHolding>
                <sharesOwnedFollowingTransaction>100</sharesOwnedFollowingTransaction>
              </nonDerivativeHolding></nonDerivativeTable>
              <reportingOwner><rptOwnerCik>0001111111</rptOwnerCik>
                <rptOwnerName>Example Capital Management</rptOwnerName></reportingOwner>
            </ownershipDocument>""",
    }

    def test_form_4_without_a_cusip_keeps_the_filed_ticker_and_price(self, issue, *_):
        """
        A reverse lookup miss must not trigger a second issue or lose the priced position.
        """
        schedule = {**self.FORM, "type": "SCHEDULE"}
        with (
            patch(
                "app.analysis.non_quarterly.xml_to_dataframe_schedule",
                return_value=_schedule_df(DENOMINATION, FUND_CIK),
            ),
            patch("app.analysis.non_quarterly.PriceFetcher.get_avg_price", return_value=12.0),
        ):
            result = get_non_quarterly_filings_dataframe(
                [schedule, self.FORM], DENOMINATION, FUND_CIK
            )
        assert result is not None
        self.assertCountEqual(result["Ticker"], ["TICK", "ACME"])
        row = result.set_index("Ticker").loc["ACME"]
        self.assertTrue(pd.isna(row["CUSIP"]))
        self.assertEqual(row["Value"], format_value(1200))
        self.assertEqual(issue.call_count, 1)

    def test_self_filing_does_not_raise_a_missing_cusip_alert(self, issue, *_):
        """
        A fund's own shares are not a holding to add to the stock master.
        """
        result = get_non_quarterly_filings_dataframe([self.FORM], DENOMINATION, "0009999999")
        self.assertIsNone(result)
        issue.assert_not_called()


class TestUpdateQuarterWithNqFilings(unittest.TestCase):
    @staticmethod
    def _quarter_df():
        """
        Builds a minimal 13F quarter DataFrame with two funds.
        """
        return pd.DataFrame(
            [
                {
                    "Fund": "Fund A",
                    "CUSIP": "CUSIP0001",
                    "Ticker": "TICK0001",
                    "Company": "ALPHA CO",
                    "Shares": 100,
                    "Delta_Shares": 10,
                    "Value_Num": 1000.0,
                    "Delta_Value_Num": 100.0,
                    "Delta": "+11.1%",
                },
                {
                    "Fund": "Fund B",
                    "CUSIP": "CUSIP0002",
                    "Ticker": "TICK0002",
                    "Company": "BETA CO",
                    "Shares": 50,
                    "Delta_Shares": 0,
                    "Value_Num": 500.0,
                    "Delta_Value_Num": 0.0,
                    "Delta": "NO CHANGE",
                },
            ]
        )

    @staticmethod
    def _nq_df(rows):
        """
        Builds the non-quarterly DataFrame returned by load_non_quarterly_data.
        """
        return pd.DataFrame(
            [
                {
                    "Fund": fund,
                    "CUSIP": cusip,
                    "Ticker": ticker,
                    "Company": company,
                    "Shares": shares,
                    "Value": value,
                    "Avg_Price": "10",
                    "Date": pd.Timestamp("2026-05-04"),
                    "Filing_Date": pd.Timestamp("2026-05-05"),
                }
                for fund, cusip, ticker, company, shares, value in rows
            ]
        )

    def test_a_late_filers_purchase_is_weighed_on_its_whole_book(self):
        """
        Fund A has yet to file: its Form 4 alone read as 100% of the fund, and as a first filing.
        """
        nq = self._nq_df([("Fund A", "CUSIP0003", "TICK0003", "Gamma Co", 25, "250")])
        with patch("app.analysis.non_quarterly.load_non_quarterly_data", return_value=nq):
            result = update_quarter_with_nq_filings(self._quarter_df(), ["Fund A"], ["Fund B"])

        purchase = result[result["Fund"] == "Fund A"]
        self.assertEqual(purchase["CUSIP"].tolist(), ["CUSIP0003"])
        self.assertEqual(purchase["Portfolio_Pct"].iloc[0], 20.0)
        self.assertTrue(purchase["Has_History"].iloc[0])

    def test_new_and_closed_positions_flagged(self):
        """
        An NQ-only CUSIP is flagged NEW; an NQ filing reporting zero shares on
        a held CUSIP is flagged CLOSE.
        """
        nq = self._nq_df(
            [
                ("Fund A", "CUSIP0003", "TICK0003", "Gamma Co", 200, "2K"),
                ("Fund A", "CUSIP0001", "TICK0001", "Alpha Co", 0, "0"),
            ]
        )

        with patch("app.analysis.non_quarterly.load_non_quarterly_data", return_value=nq):
            result = update_quarter_with_nq_filings(self._quarter_df(), ["Fund A"])

        new_row = result[(result["Fund"] == "Fund A") & (result["CUSIP"] == "CUSIP0003")].iloc[0]
        closed_row = result[(result["Fund"] == "Fund A") & (result["CUSIP"] == "CUSIP0001")].iloc[0]
        self.assertEqual(new_row["Delta"], "NEW")
        self.assertEqual(new_row["Shares"], 200)
        self.assertEqual(closed_row["Delta"], "CLOSE")
        self.assertEqual(closed_row["Shares"], 0)

    def test_price_rise_does_not_turn_a_sale_or_unchanged_position_into_a_buy(self):
        """
        The stock rose from $10 to $13. Only the shares traded contribute to the delta.
        """
        for shares, value, delta_shares, delta_value in (
            (90, "1.17K", -10, -130.0),
            (100, "1.3K", 0, 0.0),
        ):
            with self.subTest(shares=shares):
                nq = self._nq_df([("Fund A", "CUSIP0001", "TICK0001", "Alpha Co", shares, value)])
                with patch("app.analysis.non_quarterly.load_non_quarterly_data", return_value=nq):
                    result = update_quarter_with_nq_filings(self._quarter_df(), ["Fund A"])
                row = result[(result["Fund"] == "Fund A") & (result["CUSIP"] == "CUSIP0001")].iloc[
                    0
                ]
                self.assertEqual(row["Shares"], shares)
                self.assertEqual(row["Delta_Shares"], delta_shares)
                self.assertEqual(row["Delta_Value_Num"], delta_value)
                self.assertAlmostEqual(row["Delta"], float(delta_shares))

    def test_fund_without_13f_keeps_only_nq_active_rows(self):
        """
        For a fund that did not file a 13F this quarter, stale carried-over
        positions are dropped and only NQ-active rows survive.
        """
        nq = self._nq_df([("Fund A", "CUSIP0001", "TICK0001", "Alpha Co", 150, "1.5K")])

        with patch("app.analysis.non_quarterly.load_non_quarterly_data", return_value=nq):
            result = update_quarter_with_nq_filings(
                self._quarter_df(), ["Fund A", "Fund B"], idx_13f_funds=["Fund A"]
            )

        self.assertIn("CUSIP0001", set(result["CUSIP"]))
        self.assertNotIn("CUSIP0002", set(result["CUSIP"]))

    def test_filing_dated_on_or_before_the_funds_latest_13f_is_ignored(self):
        """
        A 13D/G or Form 4 dated on or before the end of the quarter of the fund's
        latest 13F is older than that 13F: the 13F's share count stands. A filing
        dated after it replaces the count.
        """
        cases = [("2026-05-04", 100), ("2026-06-30", 100), ("2026-07-01", 150)]
        for date, shares in cases:
            with self.subTest(date=date):
                nq = self._nq_df([("Fund A", "CUSIP0001", "TICK0001", "Alpha Co", 150, "1.5K")])
                nq["Date"] = date
                with (
                    patch("app.analysis.non_quarterly.load_non_quarterly_data", return_value=nq),
                    patch(
                        "app.analysis.non_quarterly.get_last_quarter_for_fund",
                        return_value="2026Q2",
                    ),
                ):
                    result = update_quarter_with_nq_filings(self._quarter_df(), ["Fund A"])

                row = result[(result["Fund"] == "Fund A") & (result["CUSIP"] == "CUSIP0001")]
                self.assertEqual(row.iloc[0]["Shares"], shares)


class TestNormalizeToListedUnits(unittest.TestCase):
    FILINGS = pd.DataFrame(
        [
            # A 13G on a foreign issuer: the count is in ordinary shares.
            {
                "Ticker": "ADRX",
                "Shares": 24_699_825,
                "Class_Pct": 12.7,
                "ADS_Ratio": float("nan"),
                "US_Issuer": False,
            },
            # A Form 4 carries no percentage of class and must be left alone.
            {
                "Ticker": "PLAIN",
                "Shares": 1_000,
                "Class_Pct": float("nan"),
                "ADS_Ratio": float("nan"),
                "US_Issuer": float("nan"),
            },
        ]
    )

    @patch("app.analysis.non_quarterly.YFinance.get_shares_outstanding")
    def test_ordinary_share_count_is_restated_into_listed_units(self, mock_outstanding):
        mock_outstanding.return_value = 39_759_402

        result = _normalize_to_listed_units(self.FILINGS.copy())

        self.assertEqual(result.loc[0, "Shares"], 4_939_965)
        self.assertEqual(result.loc[1, "Shares"], 1_000)

    @patch("app.analysis.non_quarterly.YFinance.get_shares_outstanding")
    def test_no_evidence_of_a_ratio_leaves_the_filing_untouched(self, mock_outstanding):
        for outstanding in (194_486_811, None):
            with self.subTest(outstanding=outstanding):
                mock_outstanding.return_value = outstanding
                result = _normalize_to_listed_units(self.FILINGS.copy())
                self.assertEqual(result.loc[0, "Shares"], 24_699_825)

    @patch("app.analysis.non_quarterly.YFinance.get_shares_outstanding")
    def test_a_us_issuer_is_never_restated_from_a_stale_share_count(self, mock_outstanding):
        """
        A reverse split or share issue the provider lags behind can look exactly
        like a whole depositary ratio (five here), but a US issuer has no receipts.
        """
        mock_outstanding.return_value = 39_759_402

        result = _normalize_to_listed_units(self.FILINGS.assign(US_Issuer=True))

        self.assertEqual(result.loc[0, "Shares"], 24_699_825)

    @patch("app.analysis.non_quarterly.YFinance.get_shares_outstanding")
    def test_each_ticker_is_looked_up_once(self, mock_outstanding):
        mock_outstanding.return_value = 39_759_402
        filings = pd.concat([self.FILINGS, self.FILINGS], ignore_index=True)

        _normalize_to_listed_units(filings)

        self.assertEqual(mock_outstanding.call_count, 1)


if __name__ == "__main__":
    unittest.main()
