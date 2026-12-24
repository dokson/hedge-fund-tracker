"""
Service layer for applying ticker (symbol) changes to the database. NASDAQ's feed
reports the changes on the exchanges; the SEC and FINRA those of the stocks that left one.

Kept separate from the HTTP handlers in app/server.py so the orchestration is
unit-testable without FastAPI and reusable from the CLI.
"""

import re
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import TypedDict

from app.database import load_stocks, update_ticker
from app.scraper.delistings import find_moved_tickers
from app.stocks.classification import resolve_industry
from app.stocks.libraries.nasdaq import Nasdaq
from app.stocks.libraries.openfigi import OpenFIGI
from app.stocks.libraries.yfinance import YFinance
from app.stocks.utils.identifiers import normalize_company_name, normalize_ticker
from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)

# NASDAQ's feed carries years of history, and symbols get reassigned to new
# issuers once freed. Beyond this age a reported change is far more likely to
# describe the ticker's previous occupant than a rename of what we track — the
# filings-fetch job runs several times a day, so genuine changes are seen fresh.
_MAX_CHANGE_AGE_DAYS = 90

# NASDAQ renames a deleted line to digits plus "D" (e.g. 2703355D): never a
# tradable ticker, even when the security lives on under a new CUSIP.
_DELETED_LINE_SYMBOL = re.compile(r"\d+D")


# What NASDAQ appends to the issuer: "Nexpu Ltd. Class A Ordinary Shares".
_SHARE_DESCRIPTOR = re.compile(
    r"(?:\s+class\s+[a-z])?\s+(?:common|ordinary|american\s+depositary)\s+(?:stock|shares?)"
    r"(?:\s+of\s+beneficial\s+interest)?\s*$",
    re.IGNORECASE,
)


class TickerChange(TypedDict):
    """
    A NASDAQ symbol change whose old symbol is tracked in stocks.csv.
    """

    oldSymbol: str
    newSymbol: str
    companyName: str
    cusips: list[str]
    trackedCompanies: list[str]


class SkippedChange(TickerChange):
    """
    A tracked symbol change that failed verification, with the reason.
    """

    reason: str


class TickerChangeReport(TypedDict):
    """
    Result of the NASDAQ symbol-change detection pass.
    """

    total_changes: int
    applicable: list[TickerChange]
    skipped: list[SkippedChange]


class AppliedChange(TypedDict):
    """
    A ticker change that was written to the database.
    """

    old: str
    new: str
    companyName: str


class ApplyReport(TypedDict):
    """
    Result of applying the verified NASDAQ symbol changes.
    """

    applied: list[AppliedChange]
    skipped: list[SkippedChange]
    message: str


class StaleTicker(TypedDict):
    """
    A stocks.csv row whose CUSIP now maps to a different US symbol for the
    same company on OpenFIGI.
    """

    cusip: str
    oldTicker: str
    newTicker: str
    company: str
    figiName: str


class StaleTickerReport(TypedDict):
    """
    Result of the full-database OpenFIGI reconciliation.
    """

    checked: int
    resolved: int
    candidates: list[StaleTicker]


# Legal-form and share-class boilerplate carries no identity signal.
_GENERIC_NAME_TOKENS = frozenset(
    {
        "a",
        "and",
        "b",
        "c",
        "class",
        "co",
        "common",
        "company",
        "corp",
        "corporation",
        "etf",
        "group",
        "holding",
        "holdings",
        "inc",
        "incorporated",
        "limited",
        "llc",
        "lp",
        "ltd",
        "new",
        "of",
        "ordinary",
        "plc",
        "share",
        "shares",
        "stock",
        "the",
        "trust",
    }
)
_NAME_MATCH_THRESHOLD = 0.6


def _name_tokens(name: str) -> list[str]:
    """
    Lowercases a company name and splits it into alphanumeric tokens.
    """
    return re.findall(r"[a-z0-9]+", name.lower())


def company_names_match(first: str, second: str) -> bool:
    """
    Heuristically decides whether two company names refer to the same company.

    Guards against ticker collisions: a symbol change reported for a security
    that merely reuses a ticker already assigned to a different company in
    stocks.csv must never be treated as applicable.
    """
    tokens_first, tokens_second = _name_tokens(first), _name_tokens(second)
    if not tokens_first or not tokens_second:
        return False
    if tokens_first == tokens_second:
        return True
    significant = sorted(
        (set(tokens_first) - _GENERIC_NAME_TOKENS, set(tokens_second) - _GENERIC_NAME_TOKENS),
        key=len,
    )
    if len(significant[0]) >= 2 and significant[0] <= significant[1]:
        return True
    ratio = SequenceMatcher(None, " ".join(tokens_first), " ".join(tokens_second)).ratio()
    return ratio >= _NAME_MATCH_THRESHOLD


def _norm_symbol(symbol: str) -> str:
    """
    Normalizes a ticker symbol for comparison across providers, which disagree
    on share-class separators.
    """
    return re.sub(r"[^A-Z0-9]", "", symbol.upper())


def _effective_age_days(effective: str, today: date) -> int | None:
    """
    Age in days of a NASDAQ change's effective date, or None when the feed
    omits it or the format is unrecognised.
    """
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return (today - datetime.strptime(effective, fmt).date()).days
        except ValueError:
            continue
    return None


def _verify_change(
    entry: TickerChange, destination: list[tuple[str, str]], age_days: int | None
) -> str | None:
    """
    Verifies a candidate ticker change: a placeholder destination symbol is
    rejected outright, then OpenFIGI (CUSIP identity), the change's age, the
    company-name guard, and finally whether the destination symbol is free.
    Returns None when the change is verified, otherwise the reason it must be
    skipped.

    OpenFIGI mapping the tracked CUSIP to the new symbol confirms the change
    even when the company was renamed; a mapping to any third symbol rejects
    it. Absent that, a name mismatch is NOT decisive: a genuine rebrand looks
    exactly like a collision by name alone. Two signals resolve it instead —
    a long-past effective date means the change describes a previous occupant
    of the ticker (symbols get reassigned, so the old change would rename the
    wrong company), and a destination symbol already tracked under a different
    CUSIP means applying it would collide with a distinct security.
    """
    if _DELETED_LINE_SYMBOL.fullmatch(entry["newSymbol"].strip().upper()):
        return "new symbol is NASDAQ's placeholder for a deleted line, not a ticker"
    old_norm, new_norm = _norm_symbol(entry["oldSymbol"]), _norm_symbol(entry["newSymbol"])
    figi_symbols = {
        _norm_symbol(ticker) for cusip in entry["cusips"] if (ticker := OpenFIGI.get_ticker(cusip))
    }
    if new_norm in figi_symbols:
        return None
    if figi_symbols - {old_norm, new_norm}:
        return "OpenFIGI maps the tracked CUSIP to a different ticker"
    if any(company_names_match(name, entry["companyName"]) for name in entry["trackedCompanies"]):
        return None
    if age_days is not None and age_days > _MAX_CHANGE_AGE_DAYS:
        return (
            f"change was effective {age_days} days ago, so the symbol has likely been "
            "reassigned since"
        )
    tracked_cusips = set(entry["cusips"])
    if any(cusip not in tracked_cusips for cusip, _ in destination):
        return "new symbol is already tracked under a different CUSIP"
    return None


def _classify_changes(changes: list[dict]) -> tuple[list[TickerChange], list[SkippedChange]]:
    """
    Splits NASDAQ symbol changes into (applicable, skipped) against stocks.csv.

    A change is applicable when its old symbol is tracked AND it passes
    verification (OpenFIGI CUSIP identity, then company-name guard); tracked
    tickers that fail verification are skipped (likely ticker collision).
    """
    applicable: list[TickerChange] = []
    skipped: list[SkippedChange] = []
    if not changes:
        return applicable, skipped
    stocks = load_stocks()
    if stocks.empty:
        return applicable, skipped
    by_symbol: dict[str, list[tuple[str, str]]] = {}
    for cusip, ticker, company in stocks[["Ticker", "Company"]].itertuples(name=None):
        by_symbol.setdefault(ticker, []).append((str(cusip), company))

    today = date.today()
    for change in changes:
        old_symbol = change.get("oldSymbol", "")
        matching = by_symbol.get(old_symbol)
        if not matching:
            continue
        age_days = _effective_age_days(change.get("effective", ""), today)
        entry: TickerChange = {
            "oldSymbol": old_symbol,
            "newSymbol": change.get("newSymbol", ""),
            "companyName": change.get("companyName", ""),
            "cusips": [cusip for cusip, _ in matching],
            "trackedCompanies": [company for _, company in matching],
        }
        reason = _verify_change(entry, by_symbol.get(entry["newSymbol"], []), age_days)
        if reason is None:
            applicable.append(entry)
        else:
            skipped.append({**entry, "reason": reason})
            logger.warning(
                "Skipping ticker change %s → %s (%s): NASDAQ company '%s', tracked '%s'",
                log_safe(entry["oldSymbol"]),
                log_safe(entry["newSymbol"]),
                reason,
                log_safe(entry["companyName"]),
                log_safe(", ".join(entry["trackedCompanies"])),
            )
    return applicable, skipped


def _symbol_changes() -> list[dict]:
    """
    NASDAQ's recent symbol changes, plus the tracked stocks that left their exchange
    and trade on under another symbol, which its feed does not carry.
    """
    moved = [
        {"oldSymbol": change.old, "newSymbol": change.new, "companyName": change.company}
        for change in find_moved_tickers()
    ]
    return [*Nasdaq.get_symbol_changes(), *moved]


def detect_applicable_ticker_changes() -> TickerChangeReport:
    """
    Fetch recent symbol changes and return those whose old symbol maps to
    one or more CUSIPs already tracked in stocks.csv.

    Shape: ``{"total_changes": int, "applicable": [{"oldSymbol", "newSymbol",
    "companyName", "cusips", "trackedCompanies"}, ...], "skipped": [...]}``
    where skipped entries are tracked tickers whose NASDAQ company name did not
    match the tracked company (ticker collision — needs manual review).
    """
    changes = _symbol_changes()
    applicable, skipped = _classify_changes(changes)
    return {"total_changes": len(changes), "applicable": applicable, "skipped": skipped}


def _is_cosmetic_variant(db_symbol: str, figi_symbol: str) -> bool:
    """
    Detects provider-convention differences that are the same security:
    FIGI's X-wrapped aliases for listed funds and W/WS warrant suffixes.
    """
    if (
        figi_symbol.strip("X") in (db_symbol, db_symbol.strip("X"))
        or figi_symbol == f"X{db_symbol}"
    ):
        return True

    def stem(symbol: str) -> str:
        """
        Strips a trailing warrant suffix (W or WS) from a symbol.
        """
        return symbol.removesuffix("WS") if symbol.endswith("WS") else symbol.removesuffix("W")

    return stem(db_symbol) == stem(figi_symbol)


def detect_stale_tickers() -> StaleTickerReport:
    """
    Reconciles every stocks.csv row against OpenFIGI's current US listing for
    its CUSIP.

    Complements ``detect_applicable_ticker_changes``: the NASDAQ feed only
    covers its own recent window, so older renames never appear there. A row
    is a candidate only when OpenFIGI maps the CUSIP to a different symbol
    AND the FIGI record names the same company (a reused CUSIP with a new
    issuer is never proposed).

    Shape: ``{"checked": int, "resolved": int, "candidates": [{"cusip",
    "oldTicker", "newTicker", "company", "figiName"}, ...]}``.
    """
    stocks = load_stocks()
    # Plain per-CUSIP dicts: repeated scalar .loc would go quadratic on 10k+
    # rows and returns a Series (not a value) if the index ever has dupes.
    tickers = stocks["Ticker"].astype(str).to_dict()
    companies = stocks["Company"].astype(str).to_dict()
    records = OpenFIGI.map_cusips([str(cusip) for cusip in stocks.index])
    candidates: list[StaleTicker] = []
    for cusip, record in records.items():
        figi_ticker = normalize_ticker(record.get("ticker") or "")
        if not figi_ticker:
            continue
        db_ticker = tickers.get(cusip, "")
        figi_norm, db_norm = _norm_symbol(figi_ticker), _norm_symbol(normalize_ticker(db_ticker))
        if figi_norm == db_norm or _is_cosmetic_variant(db_norm, figi_norm):
            continue
        company = companies.get(cusip, "")
        figi_name = record.get("name") or ""
        if not company_names_match(company, figi_name):
            continue
        candidates.append(
            {
                "cusip": cusip,
                "oldTicker": db_ticker,
                "newTicker": figi_ticker,
                "company": company,
                "figiName": figi_name,
            }
        )
    return {"checked": len(stocks), "resolved": len(records), "candidates": candidates}


def apply_ticker_change(change: TickerChange) -> AppliedChange | None:
    """
    Applies one verified NASDAQ change across the database. None when the old symbol
    is no longer tracked; a failed write raises.

    Yahoo's name is preferred for its cleaner form, but only when it names the
    company NASDAQ reports: for a reassigned symbol Yahoo can keep serving the
    previous occupant for months. Its industry would then be wrong too, so the
    stored one is kept. A new symbol already tracked for the same company keeps its
    stored name and industry: one ticker never carries two spellings.
    """
    old, new = change["oldSymbol"], change["newSymbol"]
    company = normalize_company_name(_SHARE_DESCRIPTOR.sub("", change["companyName"]))
    stocks = load_stocks()
    tracked = stocks.loc[stocks["Ticker"] == new, ["Company", "Industry"]].astype(str)
    yahoo_company = YFinance.get_company("", ticker=new) if tracked.empty else None
    industry = ""
    if not tracked.empty and company_names_match(tracked["Company"].iloc[0], company):
        company, industry = tracked.iloc[0]
    elif yahoo_company and company and not company_names_match(yahoo_company, company):
        logger.warning(
            "Yahoo names %s '%s', NASDAQ '%s': using NASDAQ's name and keeping the industry",
            log_safe(new),
            log_safe(yahoo_company),
            log_safe(company),
        )
    else:
        company = yahoo_company or company
        # A rename often follows a reverse merger, so the stored industry
        # describes a business the issuer has left.
        industry = resolve_industry(new, company)
    if not update_ticker(old, new, new_company=company, new_industry=industry or None):
        return None
    return {"old": old, "new": new, "companyName": company}


def apply_ticker_changes() -> ApplyReport:
    """
    Detect applicable NASDAQ ticker changes and apply each across the database.

    Shape: ``{"applied": [{"old", "new", "companyName"}, ...],
    "skipped": [...], "message": str}``.
    """
    changes = _symbol_changes()
    applicable, skipped = _classify_changes(changes)
    applied = [done for change in applicable if (done := apply_ticker_change(change))]

    if not applied:
        message = "No applicable ticker changes found."
    else:
        lines = [f"{a['old']} → {a['new']} ({a['companyName']})" for a in applied]
        message = f"Applied {len(applied)} ticker change(s):\n" + "\n".join(lines)
    if skipped:
        lines = [
            f"{s['oldSymbol']} → {s['newSymbol']} ({s['companyName']}): {s['reason']}"
            for s in skipped
        ]
        message += f"\nSkipped {len(skipped)} unverified change(s):\n" + "\n".join(lines)
    return {"applied": applied, "skipped": skipped, "message": message}
