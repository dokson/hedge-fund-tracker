"""
Restating a 13D/G share count into the units of the US-listed security.

A 13D/G reports ownership of the class, so for a foreign issuer its count is in
ordinary shares while the listed line -- and every 13F -- is in depositary
receipts. The filing reports the stake twice, as a count and as a percentage of
the class, which against the listed shares outstanding gives the ratio.

That quotient moves whenever the provider's shares outstanding are stale or a
different count, so a ratio the filing states in words always wins over it.
"""

import math

from app.utils.numbers import snap_to_simple_ratio

# Below this it is a rounded percentage, not a ratio.
_MIN_RATIO = 1.5

# Above this, neighbouring whole ratios sit closer than the quotient's error.
_MAX_CONFIRMABLE_RATIO = 10

_MAX_PLAUSIBLE_RATIO = 1000
_RATIO_TOLERANCE = 0.04


def listed_units(
    filed_shares: float,
    class_pct: float | None,
    shares_outstanding: int | None,
    stated_ratio: float | None = None,
) -> int | None:
    """
    Restates a filed share count into the units of the listed security, or None
    when the filing is already in those units or the ratio cannot be confirmed.

    ``stated_ratio`` is the ordinary shares per receipt the filing declares.
    Some filers count receipts all the same, so the measured ratio still picks
    between the two units: it must sit in the quarter of the gap (in logs)
    nearest the stated one.
    """
    if not filed_shares or filed_shares <= 0 or not shares_outstanding or shares_outstanding <= 0:
        return None
    if class_pct is None or math.isnan(class_pct) or not 0 < class_pct <= 100:
        return None

    stake_in_listed_units = (class_pct / 100) * shares_outstanding
    ratio = filed_shares / stake_in_listed_units
    if stated_ratio is not None and not math.isnan(stated_ratio):
        in_ordinary_shares = abs(math.log(ratio / stated_ratio)) <= math.log(stated_ratio) / 4
        return int(round(filed_shares / stated_ratio)) if in_ordinary_shares else None

    if not _MIN_RATIO <= ratio <= _MAX_PLAUSIBLE_RATIO:
        return None

    if ratio <= _MAX_CONFIRMABLE_RATIO:
        confirmed = snap_to_simple_ratio(ratio, tolerance=_RATIO_TOLERANCE, max_denominator=1)
        return int(round(filed_shares / confirmed)) if confirmed.is_integer() else None

    units = int(round(stake_in_listed_units))
    return units if 0 < units <= shares_outstanding else None
