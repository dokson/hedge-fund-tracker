"""
Comparing company names across filings, exchanges and data providers.
"""

import re
from difflib import SequenceMatcher

# 13F filers abbreviate issuer names; both spellings must give one key.
_ABBREVIATIONS = {
    "international": "intl",
    "financial": "finl",
    "services": "svcs",
    "brothers": "bros",
    "technologies": "tech",
    "technology": "tech",
    "pharmaceuticals": "pharma",
    "pharmaceutical": "pharma",
    "therapeutics": "therap",
    "center": "ctr",
    "centers": "ctr",
}
_LEGAL_TOKENS = re.compile(
    r"\b(?:a|ag|b|cl|co|com|common|company|corp|corporation|de|del|group|grp|hldgs?|holdings?"
    r"|inc|incorporated|limited|llc|lp|ltd|n|new|nv|of|plc|sa|stock|the|tr|trust|v)\b"
)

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


def issuer_key(name: str) -> str:
    """
    An issuer name without legal forms, state suffixes ("/DE/") and spelling variants.
    """
    words = re.sub(r"/.*$", "", name.lower()).replace("&", " and ").replace("-", " ")
    tokens = _LEGAL_TOKENS.sub(" ", re.sub(r"[^a-z0-9 ]", "", words)).split()
    return " ".join(_ABBREVIATIONS.get(token, token) for token in tokens)
