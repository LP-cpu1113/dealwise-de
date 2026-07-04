"""Calibrates the static ASSUMED_INTEREST_RATES table against the live bank
rates phase2/bank_comparison scrapes, so Step 1/3 track real market movement
instead of staying pinned to whenever the static table was last hand-curated.

Why not replace the static table outright: the 5 scraped banks each publish
only one or a few representative examples, at their own term and LTV/loan
conditions — not a full term x LTV grid (see phase2/bank_comparison/scraper.py).
There's no way to get a live, granular 10/15/20/25/30 x 80/90/100/110
replacement from what's actually published. Instead, the live scrape's
average is compared to the reference point the static table was built from,
and the whole table shifts by that difference — preserving the term/LTV
*shape* (real research went into getting that right, see
config/settings.py's own comment) while tracking overall market movement.
"""

from __future__ import annotations

import statistics

from config.settings import ASSUMED_INTEREST_RATES

# The 10y/80% cell is the static table's most liquid, directly-sourced anchor
# (Finanztip, 2026-07-01 — see config/settings.py's comment). If the static
# table is ever refreshed from a newer source, update this reference point
# to match whatever cell that refresh was anchored on.
_STATIC_REFERENCE_RATE = ASSUMED_INTEREST_RATES[10][80]


def get_calibrated_rate(term_years: int, ltv_tier: int) -> float:
    """The static table's rate for this term/tier, shifted by how far live
    bank quotes have moved from the static table's own reference point.
    Falls back to the static rate unchanged if no live data is available."""
    base_rate = ASSUMED_INTEREST_RATES[term_years][ltv_tier]
    offset = get_live_market_offset()
    if offset is None:
        return base_rate
    return max(base_rate + offset, 0.0)


def get_live_market_offset() -> float | None:
    """Live bank-average rate minus the static table's reference rate.
    None if no live bank data could be loaded (network/scrape failure) —
    callers should treat that as "no calibration available", not zero."""
    try:
        from phase2.bank_comparison.scraper import get_bank_rates

        bank_rates, _ = get_bank_rates()
    except Exception:
        return None
    if not bank_rates:
        return None
    live_avg = statistics.mean(r.effective_rate for r in bank_rates)
    return live_avg - _STATIC_REFERENCE_RATE
