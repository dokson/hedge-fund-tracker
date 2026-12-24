"""
Reads an SEC Form 25, the notice that removes a security from its exchange.

Exchanges file it as a small XML document, often with an exhibit telling in plain
words what happened; an issuer leaving by its own choice files a free-form page.
"""

import re
from datetime import datetime
from typing import NamedTuple

from bs4 import BeautifulSoup

# The rule an exchange cites is the reason of the removal (17 CFR 240.12d2-2).
_REASONS = {"(a)(1)": "redeemed", "(a)(2)": "redeemed", "(a)(3)": "converted", "(b)": "exchange"}
_WITHDRAWN = "withdrawn"
_EXCHANGES = {
    "nasdaq": "Nasdaq",
    "nyse american": "NYSE American",
    "nyse arca": "NYSE Arca",
    "new york stock exchange": "NYSE",
    "cboe": "Cboe",
}
_EFFECTIVE = re.compile(r"opening of (?:business|the trading session) on (\w+ \d{1,2}, \d{4})")
# What precedes and follows the exhibit's own account is the same legal wording in every notice.
_BOILERPLATE_START = re.compile(
    r"^.*?(?:right to receive an immediate cash payment\.|trading session on \w+ \d{1,2}, \d{4}\."
    r"|Rule 12d2-2\(b\) because,|12d2-2\(a\)\([12]\) That)\s*"
)
_BOILERPLATE_END = re.compile(r"\s*The Exchange also notifies the Securities and Exchange.*$")
_MIN_DETAILS_LENGTH = 60
_MAX_DETAILS_LENGTH = 900
_ISSUER_CLASS = re.compile(r"executive offices\)\s*(.{3,300}?)\s*\(Description of class", re.I)

# Some forms list several securities with nothing between them; "Common Stock Warrants" is one.
_SECURITY_BREAK = re.compile(
    r";|&|,(?! each)|\band\b|(?=\bwarrants? (?:to purchase|exercisable))", re.I
)
_SHARES = re.compile(
    r"common|ordinary|\bshares?\b|stock|deposit|\bAD[RS]s?\b|interest|class [a-z]\b|\bfund\b", re.I
)
_NOT_SHARES = re.compile(
    r"warrant|(?<!common )\b(?:sub)?units?\b(?! of beneficial)|\brights?\b|\bnotes?\b|debenture|\bbonds?\b"
    r"|preferred|preference|\bpfd\b",
    re.I,
)


def names_other_security(text: str) -> bool:
    """
    True when a security's name says warrant, unit, right, note, bond or preferred.
    """
    return bool(_NOT_SHARES.search(text))


class RemovalNotice(NamedTuple):
    """
    What a Form 25 says. A field the form leaves out is empty.
    """

    exchange: str
    security: str
    reason: str
    effective: str
    details: str
    url: str

    @property
    def removes_shares(self) -> bool:
        """
        False when the notice only retires warrants, units, notes or preferred stock.
        """
        return not self.security or any(
            _SHARES.search(part) and not names_other_security(part)
            for part in _SECURITY_BREAK.split(self.security)
        )


def _plain_text(markup: str) -> str:
    """
    The visible text of an HTML or plain-text document, on one line. Double quotes
    become single ones: no cell of the database's CSVs carries them.
    """
    soup = BeautifulSoup(markup, "html.parser")
    for hidden in soup(["style", "title"]):
        hidden.decompose()
    return " ".join(soup.get_text(" ").split()).replace('"', "'")


def _exchange_name(text: str) -> str:
    """
    The short name of the first known exchange a text mentions.
    """
    lowered = text.lower()
    return next((name for key, name in _EXCHANGES.items() if key in lowered), "")


def _effective_date(text: str) -> str:
    """
    The ISO date the removal takes effect, when the exhibit states it.
    """
    match = _EFFECTIVE.search(text)
    if not match:
        return ""
    try:
        return datetime.strptime(match[1], "%B %d, %Y").date().isoformat()
    except ValueError:
        return ""


def _details(exhibit: str) -> str:
    """
    The exhibit's own account of the removal, without the legal wording around it,
    cut at a sentence end when it is long.
    """
    account = _BOILERPLATE_END.sub("", _BOILERPLATE_START.sub("", exhibit))
    if len(account) > _MAX_DETAILS_LENGTH:
        account = account[:_MAX_DETAILS_LENGTH].rpartition(". ")[0] + "."
    return account[0].upper() + account[1:] if len(account) >= _MIN_DETAILS_LENGTH else ""


def parse_removal_notice(filing: str, url: str) -> RemovalNotice:
    """
    Reads the full submission text of a Form 25 found at ``url``.
    """
    documents = re.findall(r"<TYPE>.*?<TEXT>(.*?)</TEXT>", filing, re.S)
    folder, accession = url.removesuffix(".txt").rsplit("/", 1)
    folder = f"{folder}/{accession.replace('-', '')}"
    form = BeautifulSoup(documents[0], "html.parser").find("notificationofremoval")
    if form is None:
        page = _plain_text(documents[0])
        security = _ISSUER_CLASS.search(page)
        return RemovalNotice(
            exchange=_exchange_name(page),
            security=security[1] if security else "",
            reason=_WITHDRAWN,
            effective="",
            details="",
            url=f"{folder}/{accession}-index.htm",
        )

    def field(name: str) -> str:
        """
        The text of one element of the form.
        """
        node = form.find(name)
        return _plain_text(str(node)) if node else ""

    exhibit = _plain_text(documents[1]) if len(documents) > 1 else ""
    rule = field("ruleprovision").rpartition("12d2-2")[2]
    exchange = form.find("exchange")
    return RemovalNotice(
        exchange=_exchange_name(exchange.get_text(" ")) if exchange else "",
        security=field("descriptionclasssecurity"),
        reason=_REASONS.get(rule, ""),
        effective=_effective_date(exhibit),
        details=_details(exhibit),
        url=f"{folder}/xslF25X02/primary_doc.xml",
    )
