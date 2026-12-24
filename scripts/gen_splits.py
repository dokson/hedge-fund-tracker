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

After adding a fund, scan only its securities across its quarters on file,
keeping every other registry row:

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
from app.database import get_quarters_for_fund, load_hedge_funds  # noqa: E402
from app.database.splits import add_split_factors, save_split_factors  # noqa: E402
from app.utils.logger import get_logger, log_safe  # noqa: E402

logger = get_logger(__name__)


def _requested_quarters(args: argparse.Namespace) -> list[str] | None:
    """
    Scan all, named quarters, the selected funds' filing history, or just the newest.
    """
    if args.all:
        return scannable_quarters()
    if args.quarters:
        return args.quarters
    if args.fund:
        quarters = {q for fund in args.fund for q in get_quarters_for_fund(fund)}
        return scannable_quarters(list(quarters)) if quarters else []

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
        "--fund",
        action="append",
        help="Only this fund's securities, across its filing history by default (repeatable)",
    )
    args = parser.parse_args()
    if args.fund:
        names = {fund["Fund"].casefold(): fund["Fund"] for fund in load_hedge_funds()}
        unknown = [name for name in args.fund if name.casefold() not in names]
        if unknown:
            parser.error(f"Unknown fund name(s): {log_safe(', '.join(unknown))}")
        args.fund = [names[name.casefold()] for name in args.fund]

    quarters = _requested_quarters(args)
    if not quarters:
        logger.warning("No quarter has a predecessor on record; nothing to scan")
        return

    logger.progress("Scanning %s for splits...", log_safe(", ".join(quarters)))
    registry, completed = rebuild_split_registry(quarters=quarters, funds=args.fund)
    if not completed:
        logger.warning("No complete quarter transitions to scan; registry unchanged")
        return
    if args.fund:
        add_split_factors(registry)
    else:
        save_split_factors(registry, replacing=completed)
    logger.success(
        "Split registry updated: %s split(s) across %s quarter(s)", len(registry), len(completed)
    )


if __name__ == "__main__":
    main()
