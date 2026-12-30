import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlparse

from curl_cffi.requests.exceptions import RequestException

from app.database import load_stocks
from app.database.delisted import load_delisted_stocks, load_delisted_tickers
from app.scraper.delistings import (
    DelistingSourceError,
    _read_notice,
    fetch_listed_symbols,
    find_moved_tickers,
    notice_quarters,
    update_delisted_stocks,
)

NASDAQ = (
    "Symbol|Security Name|Market Category|Test Issue\n"
    "AAA|Alpha Inc. - Common Stock|Q|N\n"
    "ZTEST|Test Issue|Q|Y\n"
    "File Creation Time: 1224202606:00|||\n"
)
OTHER = (
    "ACT Symbol|Security Name|Exchange|CQS Symbol|Test Issue|NASDAQ Symbol\n"
    "BRK.B|Berkshire Hathaway Inc. Class B|N|BRK.B|N|BRK.B\n"
    "AA$A|Alpha Notes|N|AApA|N|AA-A\n"
    "BRK.W|Berkshire Hathaway Inc. Warrants|N|BRK.WS|N|BRK+\n"
    "GONB|Gone Holdings 7% Senior Notes due 2040|N|GONB|N|GONB\n"
    "ORCL$D|Oracle Corporation Preferred|N|ORCLpD|N|ORCL-D\n"
    "File Creation Time: 1224202606:00||||\n"
)
OTC = "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n20261223|BUSTQ|1|0|2|O\n"
SEC_TICKERS = {
    "fields": ["cik", "name", "ticker", "exchange"],
    "data": [
        [1004, "Moved Corp", "MOVD", "OTC"],
        [1002, "Gone Holdings", "GONE", None],
        [1002, "Gone Holdings", "GONE-PA", "NYSE"],
        [1002, "Gone Holdings", "GONB", "NYSE"],
        [1007, "Renamed Ltd", "RENMD", "OTC"],
        [1007, "Renamed Ltd", "RENMF", "OTC"],
        [1007, "Renamed Ltd", "RENWF", "OTC"],
    ],
}
FORM = """<TYPE>25-NSE
<TEXT><XML><notificationOfRemoval>
<exchange><entityName>NEW YORK STOCK EXCHANGE LLC</entityName></exchange>
<descriptionClassSecurity>{security}</descriptionClassSecurity>
<ruleProvision>17 CFR 240.12d2-2{rule}</ruleProvision>
</notificationOfRemoval></XML></TEXT>
<TYPE>EX-99.25
<TEXT><p>The Exchange intends to remove the entire class at the opening of business on
July 29, 2026, except the right to receive an immediate cash payment. Each share of Gone
Holdings was converted into USD 42.15 in cash. The Exchange also notifies the Securities
and Exchange Commission of the suspension.</p></TEXT>"""
MERGED = "(a)(3)"
FORMS = {
    "b.txt": ("Common Stock", MERGED),
    "c.txt": ("3.2% Notes due 2026", MERGED),
    "g.txt": ("Class A Warrants", MERGED),
    "h.txt": ("Ordinary Shares", "(b)"),
}
INDEX = (
    "Form Type   Company Name                 CIK     Date Filed  File Name\n"
    "25-NSE      ALPHA INC                    1001    2026-10-01  edgar/data/1/a.txt\n"
    "25          GONE HOLDINGS, INC. /DE/     1002    2026-10-02  edgar/data/1002/b.txt\n"
    "25-NSE      GONE HOLDINGS, INC. /DE/     1002    2026-10-12  edgar/data/1002/c.txt\n"
    "25-NSE      NOTES ONLY PLC               1006    2026-10-07  edgar/data/6/g.txt\n"
    "25-NSE      RENAMED LTD                  1007    2026-10-08  edgar/data/1007/h.txt\n"
    "25-NSE      BUST CORP                    1005    2026-10-05  edgar/data/5/e.txt\n"
    "25-NSE      MOVED CORP                   1004    2026-10-06  edgar/data/4/f.txt\n"
    "253G2       OTC NAME AG                  1003    2026-10-03  edgar/data/3/d.txt\n"
)
STOCKS = (
    "CUSIP,Ticker,Company,Industry\n"
    "111111101,AAA,Alpha Inc,Biotechnology\n"
    "222222101,GONE,Gone Hldgs Corp,Biotechnology\n"
    "333333101,OTCNY,OTC Name AG,Biotechnology\n"
    "444444101,BRK.B,Berkshire Hathaway Inc,Insurance\n"
    "555555101,ORCLPR,Oracle Corp,Software\n"
    "555555200,ORCLPRD,Oracle Corp,Software\n"
    "444444119,BRKWS,Berkshire Hathaway Inc,Insurance\n"
    "666666101,BUST,Bust Corp,Biotechnology\n"
    "777777101,MOVD,Moved Corp,Biotechnology\n"
    "888888101,NOTE,Notes Only plc,Biotechnology\n"
    "999999101,RENM,Renamed Ltd,Biotechnology\n"
    "888888127,NOTERT,Notes Only plc,Biotechnology\n"
    "222222AB5,GONEBOND,Gone Hldgs Corp,Biotechnology\n"
)


class TestDelistedStocks(unittest.TestCase):
    def setUp(self):
        """
        A database folder of its own, and every source served from memory.
        """
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        Path(folder.name, "stocks.csv").write_text(STOCKS, encoding="utf-8")
        self.files = {"nasdaqlisted": NASDAQ, "otherlisted": OTHER}
        self.otc = OTC
        self.index = INDEX
        self.isins = {"NYSE:ELSE": "US0000001010"}
        self.names = {}
        _read_notice.cache_clear()
        for patcher in (
            patch("app.database.DB_FOLDER", folder.name),
            patch("app.scraper.delistings.browser_get", self._market_file),
            patch("app.scraper.delistings.browser_post", self._tradingview),
            patch("app.scraper.delistings._MIN_SYMBOLS", 1),
            patch("app.scraper.delistings._get_request", self._sec_document),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _market_file(self, url, **_kwargs):
        """
        The exchange directory or the FINRA daily file a URL names; one download always drops.
        """
        is_otc = urlparse(url).hostname == "cdn.finra.org"
        if is_otc and url.endswith(f"{date.today() - timedelta(days=1):%Y%m%d}.txt"):
            raise RequestException("Connection was reset")
        text = self.otc if is_otc else self.files[Path(url).stem]
        return SimpleNamespace(ok=text is not None, text=text)

    def _tradingview(self, _url, **_kwargs):
        """
        TradingView's symbols with their name and ISIN.
        """
        data = [
            {"s": symbol, "d": [self.names.get(symbol), isin]}
            for symbol, isin in self.isins.items()
        ]
        return SimpleNamespace(ok=True, json=lambda: {"data": data})

    def _sec_document(self, url):
        """
        EDGAR's index, the SEC's ticker list or the Form 25 a URL names.
        """
        security, rule = FORMS.get(url.rsplit("/", 1)[1], (None, None))
        text = FORM.format(security=security, rule=rule) if security else self.index
        return SimpleNamespace(text=text, json=lambda: SEC_TICKERS)

    def test_only_a_removed_stock_that_trades_nowhere_is_delisted(self):
        """
        Alpha only retired a bond, the OTC name was never listed, and Bust and Moved left their
        exchange for the OTC market, where they still trade, as Renamed does under a new symbol.
        Notes Only removed its warrants: neither a share nor the rights.
        """
        self.assertEqual(update_delisted_stocks(), ["GONE"])
        self.assertEqual(load_delisted_tickers(), {"GONE"})

    def test_a_moved_stock_is_reported_with_its_new_symbol(self):
        """
        The issuer's CIK finds the new symbol; the "D" one only lasts twenty sessions.
        """
        moved = {(m.old, m.new) for m in find_moved_tickers()}
        self.assertEqual(moved, {("BUST", "BUSTQ"), ("RENM", "RENMF")})

    def test_a_row_tells_what_the_notice_on_the_shares_says(self):
        """
        Gone Holdings' newest notice retires its notes: the older one is about the stock.
        """
        update_delisted_stocks()
        row = load_delisted_stocks()["GONE"]
        self.assertEqual(
            (row["Date"], row["Exchange"], row["Security"], row["Reason"], row["Effective"]),
            ("2026-10-02", "NYSE", "Common Stock", "converted", "2026-07-29"),
        )
        self.assertEqual(
            row["Details"], "Each share of Gone Holdings was converted into USD 42.15 in cash."
        )

    def test_an_incomplete_source_changes_nothing(self):
        """
        A cut-off directory would delist every symbol after the cut, and without FINRA's files
        every stock that moved to the OTC market.
        """
        update_delisted_stocks()
        before = load_delisted_stocks()
        self.files["nasdaqlisted"] = NASDAQ.split("ZTEST")[0]
        with self.assertRaises(DelistingSourceError):
            fetch_listed_symbols()
        self.assertEqual(update_delisted_stocks(), [])
        self.files["nasdaqlisted"] = NASDAQ
        self.otc = None
        self.assertEqual(update_delisted_stocks(), [])
        self.assertEqual(load_delisted_stocks(), before)

    def test_a_row_lasts_until_the_ticker_trades_again(self):
        """
        Old notices leave the searched window, and a stock can come back after a bankruptcy.
        """
        update_delisted_stocks()
        self.index = ""
        update_delisted_stocks()
        self.assertEqual(load_delisted_tickers(), {"GONE"})
        self.otc = OTC.replace("BUSTQ", "GONE")
        update_delisted_stocks()
        self.assertEqual(load_delisted_tickers(), frozenset())

    def test_a_reused_ticker_keeps_its_old_stock_delisted(self):
        """
        An exchange can hand the symbol to another company, whose CIK differs.
        """
        update_delisted_stocks()
        self.files["nasdaqlisted"] = NASDAQ.replace("ZTEST|Test Issue|Q|Y", "GONE|Other|Q|N")
        data = [*SEC_TICKERS["data"], [2000, "Other Corp", "GONE", "Nasdaq"]]
        with patch.dict(SEC_TICKERS, {"data": data}):
            update_delisted_stocks()
        self.assertEqual(load_delisted_tickers(), {"GONE"})

    def test_a_symbol_an_etf_took_over_leaves_the_old_stock_delisted(self):
        """
        Many ETFs are missing from the SEC's list, so only the listed name tells them apart.
        """
        self.files["nasdaqlisted"] = NASDAQ.replace(
            "ZTEST|Test Issue|Q|Y", "GONE|Daily 2X Short Widget ETF|Q|N"
        )
        self.assertEqual(update_delisted_stocks(), ["GONE"])
        self.assertEqual(update_delisted_stocks(), [])
        self.assertEqual(load_delisted_tickers(), {"GONE"})

    def test_each_ticker_gets_its_own_market(self):
        """
        Alone, TradingView takes "DOW" for an index. It reads "NYSE:BRK/WS" as a division, and
        "ORCLPR" does not say which preferred it is: those get no chart rather than a wrong one.
        """
        self.otc = OTC.replace("BUSTQ", "OTCNY")
        update_delisted_stocks()
        stocks = load_stocks().set_index("Ticker")["Listing"]
        self.assertEqual(
            stocks[stocks != ""].to_dict(),
            {
                "AAA": "NASDAQ:AAA",
                "BRK.B": "NYSE:BRK.B",
                "ORCLPRD": "NYSE:ORCL/PD",
                "OTCNY": "OTC:OTCNY",
            },
        )

    def test_a_symbol_that_passed_to_another_security_gives_no_market(self):
        """
        The CUSIP we track is still the old one. BTA stayed a BlackRock trust on the SEC's list
        after the exchange had given it to an ETF; ARKD was on no SEC list at all.
        """
        fund = NASDAQ.replace("Test Issue\n", "Test Issue|ETF\n", 1).replace(
            "AAA|Alpha Inc. - Common Stock|Q|N", "AAA|Beacon Tactical Risk ETF|Q|N|Y"
        )
        self.files["nasdaqlisted"] = fund
        still_ours = [*SEC_TICKERS["data"], [1001, "Alpha Inc", "AAA", "Nasdaq"]]
        for data in (SEC_TICKERS["data"], still_ours):
            with self.subTest(lagging=data is still_ours), patch.dict(SEC_TICKERS, data=data):
                update_delisted_stocks()
                self.assertEqual(load_stocks().set_index("Ticker").loc["AAA", "Listing"], "")

    def test_a_name_the_exchange_cuts_short_does_not_hide_the_market(self):
        """
        XRPI is "XRP ETF" in the directory; TradingView's full name tells it is ours, and that
        a symbol another fund took over is not.
        """
        self.files["nasdaqlisted"] = NASDAQ.replace("Alpha Inc. - Common Stock", "XRP ETF")
        self.isins = {"NASDAQ:AAA": "US0000001010"}
        for name, market in (("Alpha Inc.", "NASDAQ:AAA"), ("Beacon Tactical Risk ETF", "")):
            with self.subTest(name=name):
                self.names = {"NASDAQ:AAA": name}
                update_delisted_stocks()
                self.assertEqual(load_stocks().set_index("Ticker").loc["AAA", "Listing"], market)

    def test_the_cusip_decides_the_market(self):
        """
        The CUSIP kept under ACXIF was ANA's receipt, not Acciona; FTEC's directory name was just
        "ETF". A delisted stock gets no market, and without TradingView the stored ones stay.
        """
        self.isins = {
            "OTC:ALNPY": "US1111111010",
            "NYSE:ORCL/PA": "US5555551010",
            "OTC:GONEF": "US2222221010",
        }
        expected = {"AAA": "OTC:ALNPY", "ORCLPR": "NYSE:ORCL/PA", "GONE": ""}
        for available in (True, False):
            with self.subTest(available=available):
                self.isins = self.isins if available else {}
                update_delisted_stocks()
                stocks = load_stocks().set_index("Ticker")["Listing"]
                self.assertEqual(stocks[list(expected)].to_dict(), expected)

    def test_an_error_page_is_not_a_notice(self):
        """
        EDGAR can answer with a page instead of the filing; that night's other data must still save.
        """
        with patch.dict(FORMS, clear=True):
            self.assertEqual(update_delisted_stocks(), [])

    def test_searched_quarters_cross_the_year(self):
        self.assertEqual(notice_quarters(date(2026, 1, 5)), [(2025, 4), (2026, 1)])
        self.assertEqual(notice_quarters(date(2025, 8, 5), full=True)[0], (2025, 1))


if __name__ == "__main__":
    unittest.main()
