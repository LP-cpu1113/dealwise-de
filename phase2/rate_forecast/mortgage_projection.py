"""Real-anchored mortgage rate projection for a specific fixed-rate term.

Same AR(1)/Ornstein-Uhlenbeck mean-reversion model as
pages/8_Interest_Rate_Forecast.py — extracted here so any other page
(e.g. the Tax Impact page's Anschlussfinanzierung/refinancing-rate estimate)
can reuse the identical, already-critiqued methodology instead of
re-deriving its own. See research/interest_rate_forecast_model_comparison.md
for why mean-reversion (not Holt's trend family) and why the reference
level is an era-weighted 1967-2002 / 2003-2026 average, not a plain pool.
"""

from __future__ import annotations

import numpy as np

from config.settings import ASSUMED_INTEREST_RATES
from phase2.mortgage_rates.fetcher import get_rate_history
from phase2.mortgage_rates.historical_1967 import get_pre_mfi_history
from phase2.rate_forecast.forecasting import fit_ar1_reversion, forecast_mean_reversion

# 10y sits right at the 5-10/over-10 boundary so it uses the shorter band;
# every longer term has no distinct official series at all, so they all
# share the one real long-term band ("Over 10 years").
_TERM_PROXY_BAND = {
    10: "5-10 years", 15: "Over 10 years", 20: "Over 10 years",
    25: "Over 10 years", 30: "Over 10 years",
}


def project_mortgage_rate(term_years: int, ltv_tier: int, years_ahead: int) -> float:
    """Real rate for `term_years` fixed, `years_ahead` from now, at the
    given LTV tier (80/90/100/110) — anchored to today's real, distinct
    rate for that exact term+tier (config.settings.ASSUMED_INTEREST_RATES),
    carried forward using the closest real MFI band's mean-reversion
    dynamics, not that band's own absolute level."""
    proxy_band = _TERM_PROXY_BAND.get(term_years, "Over 10 years")

    points, _ = get_rate_history()
    band_pts = sorted((p for p in points if p.term_band == proxy_band), key=lambda p: p.month)
    rates = [p.rate * 100 for p in band_pts]

    pre_mfi_mean = float(np.mean([p.rate * 100 for p in get_pre_mfi_history()]))
    reference_level = (float(np.mean(rates)) + pre_mfi_mean) / 2
    rho = fit_ar1_reversion(rates)

    anchor = ASSUMED_INTEREST_RATES.get(term_years, ASSUMED_INTEREST_RATES[30])[ltv_tier] * 100
    rescale = anchor / rates[-1]
    fc_rates = forecast_mean_reversion(rates[-1], reference_level, rho, years_ahead * 12)
    return float(fc_rates[-1] * rescale) / 100
