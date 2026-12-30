"""
Finds the tracked stocks that no longer trade.

A stock is delisted when the SEC holds a Form 25 (notice of removal from listing)
for its issuer and its ticker trades nowhere: not on an exchange (Nasdaq Trader's
directory), not over the counter (FINRA's daily files), and no longer quoted
according to the SEC. A Form 25 alone misleads: issuers also file one to retire a
bond or to change exchange, and a bankrupt stock often moves to the OTC market,
where it can still be bought, sometimes under a new symbol (CASI became CASIF): the
issuer's CIK finds it. The notice's own fields are saved with the stock.
"""

import re
from collections.abc import Iterable
from datetime import date, timedelta
from functools import cache
from typing import NamedTuple

from curl_cffi.requests.exceptions import RequestException

from app.database import MIN_REFERENCE_DATE, load_stocks, save_listings
from app.database.delisted import load_delisted_stocks, save_delisted_stocks
from app.scraper.removal_notice import RemovalNotice, names_other_security, parse_removal_notice
from app.scraper.sec_scraper import _get_request
from app.stocks.utils.browser_http import browser_get, browser_post
from app.stocks.utils.company_names import company_names_match, issuer_key
from app.stocks.utils.identifiers import is_equity_cusip
from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)

_DIRECTORY_URL = "https://www.nasdaqtrader.com/dynamic/SymDir/{}.txt"
# NYSE spells share classes three ways.
_DIRECTORY_FILES = {
    "nasdaqlisted": ("Symbol",),
    "otherlisted": ("ACT Symbol", "CQS Symbol", "NASDAQ Symbol"),
}
# The directory's exchange codes; NYSE American, Arca and Texas share TradingView's old AMEX.
_TRADINGVIEW_EXCHANGES = {"N": "NYSE", "A": "AMEX", "P": "AMEX", "F": "AMEX", "Z": "CBOE"}
# Every complete file ends with this line; a truncated one would delist whatever it cut off.
_DIRECTORY_TRAILER = "File Creation Time"
# Every OTC symbol that traded on a day; there is no file for a day without a session.
_OTC_URL = "https://cdn.finra.org/equity/regsho/daily/FORFshvol{:%Y%m%d}.txt"
_OTC_HEADER = "Date|Symbol|"
# Long, because an illiquid stock can go weeks without a trade and is not delisted for it.
_OTC_LOOKBACK_DAYS = 90
_MIN_OTC_SESSIONS = 40
_SYMBOLS_URL = "https://scanner.tradingview.com/america/scan"
# TradingView lists over 20,000 US securities; far fewer means a cut answer.
_MIN_SYMBOLS = 10_000
_SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
_INDEX_URL = "https://www.sec.gov/Archives/edgar/full-index/{}/QTR{}/form.idx"
_NOTICE_ROW = re.compile(r"^25(?:-NSE)?(?:/A)?\s+(.+?)\s+\d{4,10}\s+(\d{4}-\d\d-\d\d)\s+(\S+)\s*$")

# What a symbol's shape says it is: "AHL-PD", "ORCLPRD", "XYZ-WT", "GMEWS", the fifth letters
# Nasdaq reserves, and the same lines of a foreign issuer on the OTC market ("SPKWF").
_SPECIAL_SYMBOLS = {
    "preferred": re.compile(r"-P\w*$|^[A-Z]{3,}PR[A-Z]?$|^[A-Z]{4,}[PONMLZ]$"),
    "warrant": re.compile(r"-W\w*$|^[A-Z]{3,}WS$|^[A-Z]{4,}W$|^[A-Z]{3}WF$"),
    "right": re.compile(r"-R\w*$|^[A-Z]{3,}RT$|^[A-Z]{4,}R$|^[A-Z]{3}RF$"),
    "unit": re.compile(r"-U\w*$|^[A-Z]{4,}U$|^[A-Z]{3}UF$"),
}
# FINRA adds a "D" for the twenty sessions after a reverse split, then drops it.
_TEMPORARY_SYMBOL = re.compile(r"^[A-Z]{4}D$")
# These reasons replace the security itself: a symbol its issuer still has is another one.
_REPLACED = {"converted", "redeemed"}


class DelistingSourceError(RuntimeError):
    """
    A source could not be read whole, so no stock may be judged from it.
    """


class FiledNotice(NamedTuple):
    """
    A Form 25 in EDGAR's index: its filing date and the URL of its full text.
    """

    filed: str
    url: str


class ListedSymbol(NamedTuple):
    """
    A symbol in the exchange directory: its security's name, TradingView's spelling of it, and
    whether it is an ETF.
    """

    name: str
    listing: str
    etf: bool


class ChartedSymbol(NamedTuple):
    """
    A symbol as TradingView spells it ("NYSE:DOW"), with the security's name and ISIN.
    """

    listing: str
    name: str
    isin: str


class QuotedSymbol(NamedTuple):
    """
    The issuer the SEC gives a quoted symbol.
    """

    cik: int
    company: str


class MovedTicker(NamedTuple):
    """
    A tracked ticker that left its exchange and trades on under another symbol.
    """

    old: str
    new: str
    company: str


class _Scan(NamedTuple):
    """
    What one look at every source says about the tracked tickers.
    """

    rows: list[dict[str, str]]
    found: list[str]
    moved: list[MovedTicker]
    listings: dict[str, str]


def _symbol_key(symbol: str) -> str:
    """
    A symbol without the share-class separators every source writes differently. An
    underscore stays: it marks a ticker set aside ("B_OLD") because another took it.
    """
    return re.sub(r"[^A-Z0-9_]", "", symbol.upper())


def _kind(symbol: str) -> str:
    """
    What a symbol's shape says it is: common, warrant, right, unit or preferred.
    """
    matches = (kind for kind, shape in _SPECIAL_SYMBOLS.items() if shape.search(symbol.upper()))
    return next(matches, "common")


def _listed_keys(symbol: str) -> set[str]:
    """
    The keys a listed symbol may be tracked under. A preferred line ("ORCL$D") is
    stored as "ORCLPRD", or as "ORCLPR" by providers that drop the series.
    """
    # Nasdaq's own spelling of a warrant ("INFQ+") or preferred ("BAC-K") reads as another
    # company's ticker; the other columns name the same security whole.
    if re.search(r"[-+=^]", symbol):
        return set()
    base, dollar, series = symbol.partition("$")
    if not dollar:
        return {_symbol_key(symbol)}
    return {_symbol_key(f"{base}PR{series}"), _symbol_key(f"{base}PR")}


def _tradingview_listing(row: dict[str, str]) -> str:
    """
    TradingView's spelling of a directory row, empty when it has none that is safe: it reads
    "NYSE:GME/WS" as one stock divided by another.
    """
    if "Exchange" not in row:
        return f"NASDAQ:{row['Symbol']}"
    exchange = _TRADINGVIEW_EXCHANGES.get(row["Exchange"])
    base, preferred, series = row["ACT Symbol"].partition("$")
    warrant = base.endswith((".W", ".R")) or ".WS" in row["CQS Symbol"]
    if not exchange or warrant or (preferred and not series):
        return ""
    return f"{exchange}:{base}/P{series}" if preferred else f"{exchange}:{base}"


def fetch_listed_symbols() -> dict[str, ListedSymbol]:
    """
    The keys of every symbol a US exchange lists today, with the security they name.

    Raises:
        DelistingSourceError: when a file is unavailable or incomplete.
    """
    listed: dict[str, ListedSymbol] = {}
    lowercase: dict[str, ListedSymbol] = {}
    for name, symbol_columns in _DIRECTORY_FILES.items():
        response = browser_get(_DIRECTORY_URL.format(name), timeout=30)
        lines = response.text.strip().splitlines()
        if not response.ok or not lines or not lines[-1].startswith(_DIRECTORY_TRAILER):
            raise DelistingSourceError(f"{name}.txt is unavailable or incomplete")
        header = lines[0].split("|")
        for line in lines[1:-1]:
            row = dict(zip(header, line.split("|"), strict=False))
            if row["Test Issue"] == "Y":
                continue
            entry = ListedSymbol(
                row["Security Name"], _tradingview_listing(row), row.get("ETF") == "Y"
            )
            for column in symbol_columns:
                symbol = row[column]
                found = listed if symbol.isupper() else lowercase
                found.update(dict.fromkeys(_listed_keys(symbol), entry))
    # Brunswick's "BCpC" reads as Balchem's "BCPC": the real symbol wins.
    return lowercase | listed


def fetch_otc_symbols(today: date) -> set[str]:
    """
    The keys of every symbol that traded over the counter in the last three months.

    Raises:
        DelistingSourceError: when too few daily files are available.
    """
    traded: set[str] = set()
    sessions = 0
    for age in range(_OTC_LOOKBACK_DAYS):
        try:
            response = browser_get(_OTC_URL.format(today - timedelta(days=age)), timeout=30)
        except RequestException:
            continue
        if not response.ok or not response.text.startswith(_OTC_HEADER):
            continue
        sessions += 1
        rows = (line.split("|") for line in response.text.splitlines()[1:])
        traded.update(_symbol_key(row[1]) for row in rows if len(row) > 1)
    if sessions < _MIN_OTC_SESSIONS:
        raise DelistingSourceError(f"only {sessions} FINRA daily file(s) available")
    return traded


def fetch_charted_symbols() -> dict[str, ChartedSymbol]:
    """
    Every US symbol on TradingView, exchange and OTC market alike.

    Raises:
        DelistingSourceError: when TradingView's list is unavailable or incomplete.
    """
    query = {"columns": ["description", "isin"], "range": [0, 50_000]}
    try:
        response = browser_post(_SYMBOLS_URL, json=query, timeout=30)
        found = response.json()["data"] if response.ok else []
    except (RequestException, ValueError, KeyError) as exc:
        raise DelistingSourceError("TradingView's symbol list is unavailable") from exc
    if len(found) < _MIN_SYMBOLS:
        raise DelistingSourceError(f"TradingView listed only {len(found)} symbols")
    return {
        entry["s"].partition(":")[2]: ChartedSymbol(
            entry["s"], entry["d"][0] or "", entry["d"][1] or ""
        )
        for entry in found
    }


def _with_cusip_listings(listings: dict[str, str], delisted: set[str]) -> dict[str, str]:
    """
    Each ticker's market, corrected where TradingView knows its CUSIP under another symbol: a
    ticker can name two securities, a CUSIP cannot. Its name fills in a market still missing:
    the exchange calls XRPI only "XRP ETF", and its CUSIP changed.
    """
    charted = fetch_charted_symbols()
    # An ISIN is "US" + CUSIP + a check digit; a foreign one is a number that matches none of ours.
    by_cusip = {
        symbol.isin[2:11]: symbol.listing for symbol in charted.values() if len(symbol.isin) == 12
    }
    exact: dict[str, list[str]] = {}
    named: dict[str, str] = {}
    for cusip, ticker, company in load_stocks()[["Ticker", "Company"]].itertuples(name=None):
        if not isinstance(ticker, str) or ticker in delisted:
            continue
        if cusip in by_cusip:
            exact.setdefault(ticker, []).append(by_cusip[cusip])
        symbol = charted.get(ticker)
        if symbol and _names_issuer(symbol.name, str(company)):
            named[ticker] = symbol.listing
    return (named | listings) | {
        ticker: symbols[0]
        for ticker, symbols in exact.items()
        if listings.get(ticker) not in symbols
    }


def fetch_quoted_symbols() -> dict[str, QuotedSymbol]:
    """
    Every ticker the SEC still places on an exchange or on the OTC market, with its issuer.

    Raises:
        DelistingSourceError: when the SEC's list is unavailable.
    """
    response = _get_request(_SEC_TICKERS_URL)
    if response is None:
        raise DelistingSourceError("the SEC's ticker list is unavailable")
    table = response.json()
    ticker, exchange, cik, name = map(table["fields"].index, ("ticker", "exchange", "cik", "name"))
    return {
        row[ticker]: QuotedSymbol(row[cik], row[name]) for row in table["data"] if row[exchange]
    }


def fetch_removal_notices(quarters: Iterable[tuple[int, int]]) -> dict[str, list[FiledNotice]]:
    """
    Each issuer's Forms 25 in the given calendar (year, quarter) pairs, newest first.

    Raises:
        DelistingSourceError: when a quarter's EDGAR index cannot be downloaded.
    """
    notices: dict[str, list[FiledNotice]] = {}
    for year, quarter in quarters:
        response = _get_request(_INDEX_URL.format(year, quarter))
        if response is None:
            raise DelistingSourceError(f"EDGAR's {year} Q{quarter} index is unavailable")
        for line in response.text.splitlines():
            match = _NOTICE_ROW.match(line)
            if not match:
                continue
            if issuer := issuer_key(match[1]):
                url = f"https://www.sec.gov/Archives/{match[3]}"
                notices.setdefault(issuer, []).append(FiledNotice(match[2], url))
    for filed in notices.values():
        filed.sort(reverse=True)
    return notices


@cache
def _read_notice(url: str) -> RemovalNotice | None:
    """
    The Form 25 at a URL, read once however many share classes it removes; None when
    EDGAR does not answer with a filing, so the next run asks again.
    """
    response = _get_request(url)
    if response is None or "<TEXT>" not in response.text:
        return None
    return parse_removal_notice(response.text, url)


def _notice_for(ticker: str, filed: list[FiledNotice]) -> tuple[FiledNotice, RemovalNotice] | None:
    """
    The newest notice that removed this ticker, as indexed and as read.

    Issuers also retire notes and warrants this way, so a common stock needs a notice
    naming shares. A warrant, right or unit prefers the one naming its kind, else takes
    the newest that removes the shares or only says "securities", never one about another
    kind; the other special symbols ("OPENZ") do not tell theirs, so they take the newest.
    An unreadable notice ends the search, or an older one would be saved in its place.
    """
    kind = _kind(ticker)
    common = kind == "common"
    newest = None
    for entry in filed:
        notice = _read_notice(entry.url)
        if notice is None:
            return None
        if notice.removes_shares if common else kind in notice.security.lower():
            return entry, notice
        other_kind = names_other_security(notice.security) and not notice.removes_shares
        if kind == "preferred" or not other_kind:
            newest = newest or (entry, notice)
    return None if common else newest


def notice_quarters(today: date, *, full: bool = False) -> list[tuple[int, int]]:
    """
    The calendar quarters to search: the current and the previous one, or with
    ``full`` every one since the oldest tracked period.
    """
    last = today.year * 4 + (today.month - 1) // 3
    oldest = date.fromisoformat(MIN_REFERENCE_DATE)
    first = oldest.year * 4 + (oldest.month - 1) // 3 if full else last - 1
    return [(index // 4, index % 4 + 1) for index in range(first, last + 1)]


def _issuer_cik(row: dict[str, str]) -> int:
    """
    The CIK of a registry row's issuer, which EDGAR writes in the notice's own address.
    """
    return int(row["Filing"].split("/data/")[1].split("/")[0])


def _names_issuer(security: str, company: str) -> bool:
    """
    True when a listed security's name ("Oracle Corporation Depositary Shares") is the company's.
    """
    return issuer_key(security).startswith(issuer_key(company)) or company_names_match(
        security, company
    )


def _scan(*, full: bool) -> _Scan:
    """
    Judges every tracked ticker that trades nowhere: delisted, or moved to another symbol.

    Raises:
        DelistingSourceError: when a source is unavailable or incomplete.
    """
    quoted = fetch_quoted_symbols()
    listed = fetch_listed_symbols()
    over_the_counter = fetch_otc_symbols(date.today())
    notices = fetch_removal_notices(notice_quarters(date.today(), full=full))

    owners: dict[str, QuotedSymbol] = {}
    siblings: dict[tuple[int, str], list[str]] = {}
    for symbol, entry in quoted.items():
        key, kind = _symbol_key(symbol), _kind(symbol)
        # AT&T's preferred "T-PC" reads as Tutor Perini's "TPC": the real symbol wins.
        if "-" not in symbol or key not in owners:
            owners[key] = entry
        # An acquired company can keep notes listed under a symbol shaped like a stock's.
        notes = kind == "common" and key in listed and names_other_security(listed[key].name)
        if kind != "preferred" and not notes:
            siblings.setdefault((entry.cik, kind), []).append(symbol)

    market = listed.keys() | over_the_counter
    known = load_delisted_stocks()
    scan = _Scan([], [], [], {})
    seen: set[str] = set()
    stocks = load_stocks()[["Ticker", "Company", "Industry"]]
    for cusip, ticker, company, industry in stocks.itertuples(name=None):
        if not isinstance(ticker, str) or ticker in seen or not is_equity_cusip(cusip):
            continue
        seen.add(ticker)
        key, row = _symbol_key(ticker), known.get(ticker)
        owner = owners.get(key)
        listing = f"OTC:{ticker}" if key in over_the_counter else ""
        ours = True
        if key in listed:
            # A symbol can pass to another security. The SEC tells by issuer but lags: BTA still
            # was a BlackRock trust there when the exchange already listed it as an ETF.
            ours = not (listed[key].etf and industry != "ETF") and (
                owner is not None or _names_issuer(listed[key].name, str(company))
            )
            listing = listed[key].listing if ours else ""
            # "ORCLPR" names no series, so any of the issuer's could answer for it.
            if key.endswith("PR") and "/P" in listing:
                listing = ""
        if owner or key in market:
            # A new issuer on a ticker never seen delisted is a successor (Exxon Mobil).
            reused = (row is not None and owner.cik != _issuer_cik(row)) if owner else not ours
            if not reused:
                if listing:
                    scan.listings[ticker] = listing
                continue
        # A bankrupt issuer's ticker gains a "Q" when it moves to the OTC market.
        if f"{key}Q" in over_the_counter:
            scan.moved.append(MovedTicker(ticker, f"{key}Q", str(company)))
            continue
        if row is None:
            match = _notice_for(ticker, notices.get(issuer_key(str(company)), []))
            if match is None:
                continue
            entry, notice = match
            row = {
                "Ticker": ticker,
                "Company": str(company),
                "Date": entry.filed,
                "Exchange": notice.exchange,
                "Security": notice.security,
                "Reason": notice.reason,
                "Effective": notice.effective,
                "Details": notice.details,
                "Filing": notice.url,
            }
        current = []
        if row["Reason"] not in _REPLACED:
            current = siblings.get((_issuer_cik(row), _kind(ticker)), [])
        if not current:
            scan.rows.append(row)
            if ticker not in known:
                scan.found.append(ticker)
            continue
        lasting = [symbol for symbol in current if not _TEMPORARY_SYMBOL.search(symbol)]
        lasting.sort(key=lambda symbol: _symbol_key(symbol) not in market)
        # Ordinary shares ("F") are not the depositary receipts the funds hold.
        receipts = "deposit" in row["Security"].lower()
        if lasting and not (receipts and lasting[0].endswith("F")):
            new = lasting[0].replace("-WT", "WS").replace("-UN", "U").replace("-", ".")
            scan.moved.append(MovedTicker(ticker, new, quoted[lasting[0]].company))
    return scan


def update_delisted_stocks(*, full: bool = False) -> list[str]:
    """
    Updates ``delisted_stocks.csv`` and the ``Listing`` column of ``stocks.csv``; returns the
    tickers newly found delisted.

    Every row is judged again on each run: it is kept as written, and leaves when the
    stock trades again, but not when another company takes over its ticker. When a source
    is unavailable both files are left untouched; without TradingView only the markets are.
    """
    try:
        scan = _scan(full=full)
    except Exception:
        logger.error("Delisting check skipped: a source is unavailable", exc_info=True)
        return []
    save_delisted_stocks(scan.rows)
    try:
        save_listings(_with_cusip_listings(scan.listings, {row["Ticker"] for row in scan.rows}))
    except DelistingSourceError:
        logger.warning("Markets in stocks.csv left as they are", exc_info=True)
    if scan.moved:
        pairs = ", ".join(f"{moved.old} -> {moved.new}" for moved in sorted(scan.moved))
        logger.info("Still trading under another symbol: %s", log_safe(pairs, max_len=2000))
    logger.success("%d stock(s) newly found delisted, %d in all", len(scan.found), len(scan.rows))
    return scan.found


def find_moved_tickers(*, full: bool = False) -> list[MovedTicker]:
    """
    The tracked tickers that trade on under another symbol, mostly on the OTC market:
    Nasdaq's symbol-change feed does not report those moves. Empty when a source is
    unavailable.
    """
    try:
        return _scan(full=full).moved
    except Exception:
        logger.error("Moved tickers not checked: a source is unavailable", exc_info=True)
        return []
