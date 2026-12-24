"""
Scan the saved 13F filings for rows priced unlike their CUSIP and update the
register database/filing_anomalies.csv, auto-correcting the unambiguous ones;
then warn about 13Fs the tracked funds filed on EDGAR that are not saved here.

Corrections take effect when the filing is parsed again:
    pipenv run check-filings
    pipenv run regenerate <fund ...>
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.database import (  # noqa: E402
    MIN_REFERENCE_DATE,
    get_funds_missing_quarters,
    load_hedge_funds,
)
from app.database.filing_anomalies import check_filings  # noqa: E402
from app.scraper.sec_scraper import filed_13f_quarters  # noqa: E402
from app.utils.logger import get_logger, log_safe  # noqa: E402

logger = get_logger(__name__)


def warn_missing_filings() -> None:
    """
    Warn about each quarter a fund has no saved 13F for although it filed one. A quarter the
    fund never reported (not yet a filer, or below the threshold) is not a gap in the database.
    """
    ciks = {str(fund["Fund"]): str(fund["CIK"]) for fund in load_hedge_funds()}
    for fund, quarters in sorted(get_funds_missing_quarters().items()):
        filed = filed_13f_quarters(ciks[fund], MIN_REFERENCE_DATE)
        if filed is None:
            logger.warning("%s: EDGAR's filing list is unavailable, gaps unchecked", log_safe(fund))
            continue
        missing = [quarter for quarter in quarters if quarter in filed]
        if missing:
            logger.warning(
                "%s has no 13F saved for %s: run `pipenv run regenerate`",
                log_safe(fund),
                ", ".join(missing),
            )


if __name__ == "__main__":
    check_filings()
    warn_missing_filings()
