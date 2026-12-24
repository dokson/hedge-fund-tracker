"""
Update database/delisted_stocks.csv: the tracked stocks no US exchange lists any
more, with the SEC Form 25 that confirms each delisting.

    pipenv run check-delistings          # notices of the current and previous quarter
    pipenv run check-delistings --all    # every notice since the oldest tracked quarter
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.scraper.delistings import update_delisted_stocks  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find the tracked stocks that were delisted.")
    parser.add_argument("--all", action="store_true", help="Search every tracked quarter")
    update_delisted_stocks(full=parser.parse_args().all)
