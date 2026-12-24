import sys
from datetime import date
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

from app.analysis.filing_anomalies import render_anomalies_markdown
from app.database import clean_stocks, get_funds_missing_quarters, sort_stocks
from app.database.filing_anomalies import check_filings
from app.scraper.delistings import update_delisted_stocks
from app.scraper.sec_scraper import SubmissionSnapshot
from app.utils.github import raised_alerts
from app.utils.run_summary import (
    FetchRunSummary,
    render_markdown,
    render_missing_quarters_markdown,
    write_step_summary,
)
from database.updater import run_all_funds_report, run_fetch_nq_filings

if __name__ == "__main__":
    print("::group::📅 Fetching 13F Reports")
    snapshot = SubmissionSnapshot()
    reports_saved = run_all_funds_report(snapshot=snapshot)
    print("::endgroup::✅ 13F reports fetched successfully.")

    print("::group::📜 Fetching Non-Quarterly Filings")
    nq = run_fetch_nq_filings(snapshot=snapshot)
    del snapshot
    print("::endgroup::✅ Non-Quarterly filings fetched successfully.")

    print("::notice title=Stocks Database Maintenance::🧹 Cleaning stocks database...")
    clean_stocks()
    print("::notice title=Stocks Database Maintenance::🗃️ Sorting stocks database...")
    sort_stocks()
    print("::notice title=Stocks Database Maintenance::✅ Stocks database maintenance completed.")

    print("::group::🪦 Checking for delisted stocks")
    # The week's last run searches every quarter: a newly tracked fund can bring old delistings.
    delisted = update_delisted_stocks(full=date.today().weekday() == 5)
    print("::endgroup::✅ Delisting check completed.")

    print("::group::🔎 Checking filings for CUSIP anomalies")
    anomalies = check_filings()
    print("::endgroup::✅ Filing check completed.")

    write_step_summary(
        render_markdown(
            FetchRunSummary(
                funds=nq.funds,
                reports_saved=reports_saved,
                nq_rows_saved=nq.rows_saved,
                nq_failed_funds=nq.failed_funds,
                nq_saved=nq.saved,
                alerts=tuple(raised_alerts()),
            )
        )
    )
    if delisted:
        write_step_summary("## Newly delisted\n\n" + ", ".join(sorted(delisted)))
    write_step_summary(render_anomalies_markdown(anomalies))
    write_step_summary(render_missing_quarters_markdown(get_funds_missing_quarters()))
