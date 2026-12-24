import re
import warnings
from collections import deque
from collections.abc import Mapping

import lxml.etree as etree
import pandas as pd
from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning
from bs4.dammit import EncodingDetector

from app.utils.logger import get_logger, log_safe

logger = get_logger(__name__)

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# Strip ``<!ENTITY ...>`` and ``<!DOCTYPE ...>`` declarations before parsing.
# We use lxml's HTML parser, which does not
# resolve external entities, so XXE is not exploitable today. This sanitiser
# is belt-and-suspenders: if a future change switches to ``lxml-xml`` or a
# different parser that honours DTDs, SEC filings cannot smuggle in external
# entity references that exfiltrate local files or trigger SSRF.
# We strip ENTITY first so the subsequent DOCTYPE match doesn't have to deal
# with nested ``>`` characters inside the internal subset.
_ENTITY_RE = re.compile(rb"<!ENTITY[^>]*>", re.IGNORECASE)
_DOCTYPE_RE = re.compile(rb"<!DOCTYPE[^>]*>", re.IGNORECASE)
# A title of class naming the option itself ("PUT", "CALLS", "PUT OPTION"): some filers mark
# an option there and leave <putCall> empty, so the row would otherwise read as shares.
_OPTION_CLASS_RE = re.compile(r"^\s*(PUT|CALL)S?(\s+OPTIONS?)?\s*$", re.IGNORECASE)
_HOLDING_FIELDS = {"nameofissuer", "cusip", "value", "sshprnamt", "putcall", "titleofclass"}


class UnparseableHoldingsError(ValueError):
    """
    A 13F information table whose entries cannot be told apart from "the fund holds nothing".
    """


def _sanitize_xml(content):
    """
    Remove DOCTYPE/ENTITY declarations from raw filing bytes.
    Accepts ``str`` or ``bytes`` and always returns ``bytes`` (the form
    BeautifulSoup prefers and which avoids decode round-trips).
    """
    if isinstance(content, str):
        content = content.encode("utf-8")
    content = _ENTITY_RE.sub(b"", content)
    return _DOCTYPE_RE.sub(b"", content)


def _get_tag_text(element, tag_suffix):
    """
    Safely find a tag by its suffix and return its stripped text, or None.
    """
    if not element:
        return None
    tag = element.find(lambda t: t.name.endswith(tag_suffix))
    if tag:
        value_tag = tag.find("value")
        if value_tag:
            return value_tag.text.strip()
        return tag.text.strip()
    return None


def xml_to_dataframe_13f(
    xml_content, corrections: Mapping[tuple[str, str], str] | None = None
) -> pd.DataFrame:
    """
    Parses the XML content of a 13F filing and returns the data as a Pandas DataFrame.

    ``corrections`` maps (filed CUSIP, upper-cased filed name) to the CUSIP the
    issuer really has (see app.database.filing_anomalies); it is applied before
    rows are grouped by CUSIP, so a corrected row merges as a correct filing would.
    """
    # Match the tolerant lxml HTML builder's encoding order, including a bad XML declaration.
    detector = EncodingDetector(_sanitize_xml(xml_content), is_html=True)
    for encoding in detector.encodings:
        try:
            parser = etree.HTMLParser(encoding=encoding, no_network=True)
            root = etree.HTML(detector.markup, parser=parser)
            # lxml decodes on read: a stray byte must fail here, where the next encoding is tried.
            if root is not None:
                deque(root.itertext(), maxlen=0)
            break
        except UnicodeDecodeError, LookupError, etree.ParserError:
            continue
    else:
        raise UnparseableHoldingsError("The 13F information table has no readable encoding")

    columns = ["Company", "CUSIP", "Value", "Shares", "Put/Call"]
    data = []
    for info_table in root.iter() if root is not None else ():
        if not isinstance(info_table.tag, str) or not info_table.tag.endswith("infotable"):
            continue
        fields = {}
        for tag in info_table.iterdescendants():
            if not isinstance(tag.tag, str):
                continue
            key = tag.tag.rsplit(":", 1)[-1]
            if key not in _HOLDING_FIELDS:
                key = next((name for name in _HOLDING_FIELDS if key.endswith(name)), "")
            if not key or key in fields:
                continue
            nested = tag.find(".//value")
            source = nested if nested is not None else tag
            fields[key] = "".join(source.itertext()).strip()
        company = fields.get("nameofissuer")
        cusip = fields.get("cusip")
        value = fields.get("value")
        shares = fields.get("sshprnamt")
        put_call = fields.get("putcall") or ""
        title = fields.get("titleofclass") or ""
        if not put_call and _OPTION_CLASS_RE.match(title):
            put_call = title.split()[0].title()

        data.append([company, cusip, value, shares, put_call])

    if not data:
        raise UnparseableHoldingsError("The 13F information table has no entries")

    df = pd.DataFrame(data, columns=columns)

    df = df[df["Put/Call"] == ""].drop("Put/Call", axis=1)

    # PRN (principal-amount) rows are kept on purpose: the saved per-fund CSV
    # must stay a faithful record of the filing, debt positions included.
    # Equity-only views belong to the analysis layer on top.

    df = df[(df["Value"] != "0") & (df["Shares"] != "0")]

    df["Company"] = df["Company"].str.strip().str.replace(r"\s+", " ", regex=True)
    df["CUSIP"] = df["CUSIP"].str.upper()
    if corrections:
        fixed_cusips: list[str] = []
        for cusip, company in zip(df["CUSIP"], df["Company"], strict=True):
            fixed = corrections.get((cusip, company.upper()))
            if fixed:
                logger.info(
                    "Filing correction: %s filed as %s, booked as %s",
                    log_safe(company),
                    log_safe(cusip),
                    log_safe(fixed),
                )
            fixed_cusips.append(fixed or cusip)
        df["CUSIP"] = fixed_cusips
    df["Value"] = pd.to_numeric(df["Value"], errors="coerce")
    df["Shares"] = pd.to_numeric(df["Shares"], errors="coerce")

    # Unparseable numbers must surface, not silently corrupt the report
    unparseable_mask = df["Value"].isna() | df["Shares"].isna()
    if unparseable_mask.any():
        logger.warning(
            "Dropped %d row(s) with unparseable Value/Shares from 13F filing",
            int(unparseable_mask.sum()),
        )
        if unparseable_mask.all():
            raise UnparseableHoldingsError(
                f"All {len(df)} position(s) in the 13F information table have unreadable numbers"
            )
        df = df[~unparseable_mask]
    df["Shares"] = df["Shares"].astype(int)

    # Some funds report Value in thousands instead of full dollars (SEC XML
    # spec requires full dollars). Median implied price < $0.50 across an
    # institutional portfolio is only possible if scaled by 1000.
    implied_prices = (df["Value"] / df["Shares"].replace(0, pd.NA)).dropna()
    if implied_prices.empty:
        return df
    median_price = float(implied_prices.median())
    PRICE_THRESHOLD = 0.50

    if median_price < PRICE_THRESHOLD:
        df["Value"] = df["Value"] * 1000

    return df.groupby(["CUSIP"], as_index=False).agg(
        {"Company": "max", "Value": "sum", "Shares": "sum"}
    )


_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twelve": 12,
    "fifteen": 15,
    "twenty": 20,
    "twenty-five": 25,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "one-hundred": 100,
}
_MAX_ADS_RATIO = 1000

# "ADSs, each representing twenty-five common shares", "ADR Representing 1 Ord Shs".
_ADS_RATIO_RE = re.compile(
    r"\b(?:deposit[ao]ry\s+(?:shares?|receipts?)|AD[SR]s?)\b[^.;]{0,60}?"
    r"\brepresent(?:s|ing)\s+([\w-]+)\s[^.;]{0,40}?\b(?:shares?|shs)\b",
    re.IGNORECASE,
)


def _stated_ads_ratio(title, text):
    """
    The ordinary shares per depositary receipt a 13D/G declares, or None.

    The title of the class describes the security itself; elsewhere in the text a
    ratio counts only when it is the only one, since other issuers may be cited.
    """
    for source in (title or "", text):
        ratios = set()
        for word in _ADS_RATIO_RE.findall(source):
            ratio = int(word) if word.isdecimal() else _NUMBER_WORDS.get(word.lower())
            if ratio and ratio <= _MAX_ADS_RATIO:
                ratios.add(ratio)
        if ratios:
            return ratios.pop() if len(ratios) == 1 else None
    return None


def xml_to_dataframe_schedule(xml_content):
    """
    Parses the XML content of a Schedule 13G/D filing and returns the data as a Pandas DataFrame.
    """
    soup_xml = BeautifulSoup(_sanitize_xml(xml_content), "lxml")

    columns = [
        "Company",
        "CUSIP",
        "CIK",
        "Shares",
        "Class_Pct",
        "Owner_CIK",
        "Owner",
        "Date",
        "ADS_Ratio",
        "US_Issuer",
    ]

    data = []

    form_data = soup_xml.find("formdata")
    company = _get_tag_text(form_data, "issuername")
    cusip = _get_tag_text(form_data, "issuercusipnumber") or _get_tag_text(form_data, "issuercusip")
    cik = _get_tag_text(form_data, "issuercik")
    date = _get_tag_text(form_data, "dateofevent") or _get_tag_text(
        form_data, "eventdaterequiresfilingthisstatement"
    )
    ads_ratio = _stated_ads_ratio(
        _get_tag_text(form_data, "securitiesclasstitle"),
        form_data.get_text(" ") if form_data else "",
    )
    # EDGAR writes a US state as two letters, any other place with a digit in it.
    issuer_info = form_data.find("issuerinfo") if form_data else None
    us_issuer = (_get_tag_text(issuer_info, "stateorcountry") or "").isalpha()

    for reporting_person in soup_xml.find_all(
        "coverpageheaderreportingpersondetails"
    ) or soup_xml.find_all("reportingpersoninfo"):
        shares = _get_tag_text(reporting_person, "aggregateamountowned") or _get_tag_text(
            reporting_person, "reportingpersonbeneficiallyownedaggregatenumberofshares"
        )
        # Percentage of the class: the only figure in the filing that ties the
        # reported share count to the size of the class it belongs to, which is
        # what reconciles a depositary receipt with its underlying shares.
        class_pct = _get_tag_text(reporting_person, "classpercent") or _get_tag_text(
            reporting_person, "percentofclass"
        )
        owner_cik = _get_tag_text(reporting_person, "rptownercik") or _get_tag_text(
            reporting_person, "reportingpersoncik"
        )
        owner_name = _get_tag_text(reporting_person, "reportingpersonname")

        data.append(
            [
                company,
                cusip,
                cik,
                shares,
                class_pct,
                owner_cik,
                owner_name,
                date,
                ads_ratio,
                us_issuer,
            ]
        )

    df = pd.DataFrame(data, columns=columns)

    df["Company"] = df["Company"].str.replace(r"\s+", " ", regex=True)
    df["CUSIP"] = df["CUSIP"].str.upper()
    df["CIK"] = df["CIK"].str.strip()
    df["Shares"] = pd.to_numeric(df["Shares"], errors="coerce").fillna(0).astype(int)
    df["Class_Pct"] = pd.to_numeric(df["Class_Pct"], errors="coerce")
    df["ADS_Ratio"] = pd.to_numeric(df["ADS_Ratio"], errors="coerce")
    df["Owner_CIK"] = df["Owner_CIK"].str.strip()
    df["Owner"] = df["Owner"].str.upper()
    df["Date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y", errors="coerce")

    return df


_COMMON_TITLE_RE = re.compile(r"\b(?:COMMON|ORDINARY)\b")
_NON_COMMON_TITLE_RE = re.compile(r"\b(?:PREFERRED|PREFERENCE|WARRANTS?|RIGHTS?|UNITS?|NOTES?)\b")
_CLASS_DESIGNATOR_RE = re.compile(r"\b(?:CLASS|SERIES)\s+([A-Z0-9]+)\b")


def _security_class(title):
    """
    Maps a Form 4 security title to a class key: wording variants of the same
    common class (e.g. with or without the par value) share a key, while a
    distinct class designator or a non-common security keeps its own.
    """
    normalized = re.sub(r"\s+", " ", (title or "").upper()).strip()
    if _COMMON_TITLE_RE.search(normalized) and not _NON_COMMON_TITLE_RE.search(normalized):
        designator = _CLASS_DESIGNATOR_RE.search(normalized)
        return ("COMMON", designator.group(1) if designator else "")
    return ("OTHER", normalized)


def _pick_form4_class(classes: list[tuple[str, str]], ticker: str | None):
    """
    Chooses the Form 4 security class to report: the common class without a
    designator, else common Class A, else the first common class, else the first
    class listed. Warns when several distinct common designators are present.
    """
    common = [c for c in classes if c[0] == "COMMON"]
    if len(common) > 1:
        logger.warning(
            "Form 4 for %s lists several common classes (%s): choosing one",
            log_safe(ticker),
            log_safe(", ".join(c[1] or "-" for c in common)),
        )
    # On dual-class issuers the unlisted class (often B) can be listed first.
    for designator in ("", "A"):
        if ("COMMON", designator) in common:
            return ("COMMON", designator)
    return next(iter(common or classes), None)


def xml_to_dataframe_4(xml_content):
    """
    Parses the XML content of a Form 4 filing and returns the data as a Pandas DataFrame.
    It correctly extracts the final share ownership for each reporting owner.

    Positions are tracked per security class, and only one class is reported
    because different classes are different securities: the common class picked
    by ``_pick_form4_class``, or the first class listed when none looks like
    common stock. Within that class the latest post-transaction
    amount of each ownership nature (direct, and each kind of indirect) is summed.
    """
    soup_xml = BeautifulSoup(_sanitize_xml(xml_content), "lxml")

    columns = ["Company", "Ticker", "CIK", "Shares", "Owner_CIK", "Owner", "Date"]
    data = []

    issuer = soup_xml.find("issuer")
    company = _get_tag_text(issuer, "issuername")
    ticker = _get_tag_text(issuer, "issuertradingsymbol")
    cik = _get_tag_text(issuer, "issuercik")
    date = _get_tag_text(soup_xml, "periodofreport")

    owner_shares: dict[tuple[str, str], dict[tuple[str, str], float]] = {}

    def process_item(item):
        """
        Helper to extract holding info from a transaction or holding tag.
        """
        raw_shares = _get_tag_text(item, "sharesownedfollowingtransaction")
        if raw_shares is None:
            logger.warning("Form 4: skipping item without sharesownedfollowingtransaction")
            return
        try:
            shares_post = float(raw_shares.replace(",", ""))
        except ValueError:
            logger.warning(
                "Form 4: skipping item with unparseable share count %s", log_safe(raw_shares)
            )
            return
        ownership_nature = item.find("ownershipnature")
        direct_indirect = _get_tag_text(ownership_nature, "directorindirectownership")
        nature_of_ownership = _get_tag_text(ownership_nature, "natureofownership") or "Direct"

        key = (str(direct_indirect).strip().upper(), str(nature_of_ownership).strip().upper())
        security_class = _security_class(_get_tag_text(item, "securitytitle"))
        owner_shares.setdefault(security_class, {})[key] = shares_post

    non_derivative_table = soup_xml.find("nonderivativetable")
    if isinstance(non_derivative_table, Tag):
        for child in non_derivative_table.children:
            if (
                isinstance(child, Tag)
                and child.name
                and (
                    "nonderivativetransaction" in child.name or "nonderivativeholding" in child.name
                )
            ):
                process_item(child)

    chosen_class = _pick_form4_class(list(owner_shares), ticker)
    total_shares = int(sum(owner_shares[chosen_class].values())) if chosen_class else 0

    for reporting_person in soup_xml.find_all("reportingowner"):
        owner_cik = _get_tag_text(reporting_person, "rptownercik")
        owner_name = _get_tag_text(reporting_person, "rptownername")

        data.append([company, ticker, cik, total_shares, owner_cik, owner_name, date])

    df = pd.DataFrame(data, columns=columns)

    df["Company"] = df["Company"].str.replace(r"\s+", " ", regex=True)
    df["Ticker"] = df["Ticker"].str.replace(r"[^a-zA-Z0-9]", "", regex=True).str.upper()
    df["CIK"] = df["CIK"].str.strip()
    df["Shares"] = pd.to_numeric(df["Shares"], errors="coerce").fillna(0).astype(int)
    df["Owner_CIK"] = df["Owner_CIK"].str.strip()
    df["Owner"] = df["Owner"].str.upper()
    df["Date"] = pd.to_datetime(df["Date"], format="%Y-%m-%d", errors="coerce")

    return df
