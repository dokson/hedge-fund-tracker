"""
Generate database/splits.csv — the stock-split registry.

Records the securities whose filed share counts were restated by a split, so
comparisons can put both quarters on the same share basis (see
app/analysis/splits.py). The saved per-fund CSVs decide which securities are
worth a price-provider lookup; the provider decides whether a split happened.

Incremental by default: only the newest quarter is rescanned and the other
quarters keep their rows, because a provider sweep is paced and a full rebuild
costs hundreds of lookups.

    pipenv run gen-splits                  # newest quarter only
    pipenv run gen-splits 2026Q1 2026Q2    # named quarters
    pipenv run gen-splits --all            # every quarter on record

After adding a fund, scan only the securities it holds, which takes seconds
instead of about 20 minutes and keeps every other registry row:

    pipenv run gen-splits --fund Ophir --fund "Broad Peak"
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.analysis.splits import (  # noqa: E402
    latest_scannable_quarter,
    rebuild_split_registry,
    scannable_quarters,
)
from app.database.splits import add_split_factors, save_split_factors  # noqa: E402
from app.utils.logger import get_logger, log_safe  # noqa: E402

logger = get_logger(__name__)


def _requested_quarters(args: argparse.Namespace) -> list[str] | None:
    """
    The quarters to scan: every one on record for --all, the named ones, or the
    newest by default. None means nothing is scannable.
    """
    if args.all:
        return scannable_quarters()
    if args.quarters:
        return args.quarters

    latest = latest_scannable_quarter()
    return [latest] if latest else None


def main() -> None:
    """
    Rebuild the split registry for the requested quarters.
    """
    parser = argparse.ArgumentParser(description="Scan the saved 13F filings for stock splits.")
    parser.add_argument("quarters", nargs="*", help="Quarters to scan (default: the newest)")
    parser.add_argument("--all", action="store_true", help="Scan every quarter on record")
    parser.add_argument(
        "--fund", action="append", help="Only look up the securities this fund holds (repeatable)"
    )
    args = parser.parse_args()

    quarters = _requested_quarters(args)
    if not quarters:
        logger.warning("No quarter has a predecessor on record; nothing to scan")
        return

    logger.progress("Scanning %s for splits...", log_safe(", ".join(quarters)))
    registry = rebuild_split_registry(quarters=quarters, funds=args.fund)
    if args.fund:
        add_split_factors(registry)
    else:
        save_split_factors(registry, replacing=quarters)
    logger.success(
        "Split registry updated: %s split(s) across %s quarter(s)", len(registry), len(quarters)
    )


if __name__ == "__main__":
    main()
