"""Interest Rate Forecast.

Shows a real, distinct rate today for each of 10/20/30-year fixed terms
(config.settings.ASSUMED_INTEREST_RATES, 80% LTV column — verbatim
verified against Finanztip.de, 2026-07-01), each carried forward using
the closest real MFI-Zinsstatistik band's mean-reversion *dynamics* — not
its absolute level, since no German statistic has ever tracked 20/30-year
fixations as separate historical series (only up to 1yr / 1-5yr / 5-10yr
/ over 10yr exist). Same rescale-to-a-real-anchor technique as
pages/3_Estimated_Rent_and_History.py.

Why mean-reversion (forecast_mean_reversion), not Holt's trend family
(plain or damped): interest rates are a textbook mean-reverting series
(central banks explicitly target a stable/neutral level), not a series
with a persistent directional trend like sales or prices. Holt's, in any
damping, can only ever decelerate whatever trend is currently in the
fitted window — it structurally cannot predict a reversal. Since today's
rate sits above every reasonable recent-history reference, Holt's-family
forecasts all pointed further up, contradicting both the mean-reversion
logic and real market commentary (Interhyp bank panel, June 2026:
"a strong decline is not to be expected [but] capital market rates
should come down somewhat"). The reversion speed (rho) is estimated
from the real data via AR(1)/Ornstein-Uhlenbeck autocorrelation — but
the *level* it reverts to is NOT: this project found the same band's
full-history mean ranges from 2.4% to 7.75% depending only on which
years you happen to average (see research/interest_rate_forecast_model_comparison.md),
which makes a single "historical mean" an easily cherry-picked, unstable
target. Reference level used here: the average of the whole 1967-2002
era's mean and the whole 2003-2026 era's mean, each ERA weighted
equally (not a naive pool of raw points, which would let 2003-2026's
281 monthly points swamp 1967-2002's 35 annual ones and understate how
high rates ran before the 2010s ZIRP decade) — reflecting the real,
current "r-star may have risen back toward pre-ZIRP norms" argument
(Fed/ECB research, L. Summers).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config.settings import ASSUMED_INTEREST_RATES
from phase2.mortgage_rates.fetcher import get_rate_history
from phase2.mortgage_rates.historical_1967 import get_pre_mfi_history
from phase2.rate_forecast.forecasting import backtest, fit_ar1_reversion, fit_holt, forecast, forecast_mean_reversion

_SHOCK_FORECAST_ORIGIN = date(2021, 12, 1)   # last month before the 2022 ECB hiking cycle began
_SHOCK_WINDOW_END = date(2023, 1, 1)

# Which real MFI band's growth shape backs each fixed term — 10y sits right
# at the 5-10/over-10 boundary so it uses the shorter band; 20/30y have no
# distinct official series at all, so they share the one real long-term
# band ("Over 10 years"), just anchored to their own real rate today.
_TERM_PROXY_BAND = {10: "5-10 years", 20: "Over 10 years", 30: "Over 10 years"}
_TERM_COLORS = {10: "#2a78d6", 20: "#c0562e", 30: "#c9a227"}


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)
    return f"rgba({r},{g},{b},{alpha})"

st.title("8 — Interest Rate Forecast")
st.caption("Real rate today per fixed term, projected using the closest real historical growth trend.")

st.warning(
    "German mortgage rate history goes back to **1967**, with longer fixed-rate periods available "
    "from **2003** onward. Rates declined following the 2008 financial crisis and the subsequent "
    "eurozone debt crisis, as the ECB lowered interest rates to support the weak economy and make "
    "borrowing and refinancing cheaper. They remained exceptionally low from the mid-2010s, reaching "
    "historic lows in **2020–2021**, before rising sharply from **2022** as high inflation led to "
    "rapid interest rate increases. Future rates are projected **30 years ahead** using **mean "
    "reversion** toward long-term levels."
)

with st.spinner("Loading historical rates..."):
    points, fetched_at = get_rate_history()

bands: dict[str, list] = {}
for p in points:
    bands.setdefault(p.term_band, []).append(p)
for band in bands:
    bands[band] = sorted(bands[band], key=lambda pt: pt.month)

years_ahead = 30  # fixed, not user-adjustable — the longest term this page covers (30y fixed rate)
periods_ahead = years_ahead * 12

today_year_month = date.today()

_pre_mfi_points = sorted(get_pre_mfi_history(), key=lambda p: p.month)
_pre_mfi_mean = float(np.mean([p.rate * 100 for p in _pre_mfi_points]))
_pre_mfi_months = [p.month for p in _pre_mfi_points]
_pre_mfi_rates = [p.rate * 100 for p in _pre_mfi_points]

fig = go.Figure()
# Real size of the actual 2022 shock (same "Over 10 years" band used in the
# stress-test section below, same definition: 2021 low to 2023 high) — not
# a guess, and not a separate number from the stress test's own data.
_shock_ref_pts = sorted(bands["Over 10 years"], key=lambda p: p.month)
_shock_ref_rates = np.array([p.rate * 100 for p in _shock_ref_pts])
_shock_ref_years = np.array([p.month.year for p in _shock_ref_pts])
_SHOCK_SIZE_PP = float(
    _shock_ref_rates[_shock_ref_years == 2023].max() - _shock_ref_rates[_shock_ref_years == 2021].min()
)

for term, proxy_band in _TERM_PROXY_BAND.items():
    pts = bands[proxy_band]
    months = [pt.month for pt in pts]
    rates = [pt.rate * 100 for pt in pts]

    # Reversion target = average of this band's own 2003-2026 mean and the
    # 1967-2002 blended mean, each era weighted equally — not a naive pool
    # (which would let the 281 monthly 2003+ points swamp the 35 annual
    # 1967-2002 points and understate how high rates ran before the
    # 2010s ZIRP decade). Reflects the real "r-star may have risen back
    # toward pre-ZIRP norms" argument (Fed/ECB research, L. Summers) —
    # see research/interest_rate_forecast_model_comparison.md.
    reference_level = (float(np.mean(rates)) + _pre_mfi_mean) / 2
    rho = fit_ar1_reversion(rates)
    fc_rates = forecast_mean_reversion(rates[-1], reference_level, rho, periods_ahead)
    future_months = pd.date_range(months[-1], periods=periods_ahead + 1, freq="MS")[1:]

    anchor = ASSUMED_INTEREST_RATES[term][80] * 100
    rescale = anchor / rates[-1]
    real_hist = [r * rescale for r in rates]
    real_fc = [r * rescale for r in fc_rates]

    color = _TERM_COLORS[term]
    if term == 20:
        # Reference rescale for the ONE shared pre-MFI line below — "Over 10
        # years" is the longest/most representative real band, and 20y is
        # the first term that uses it as its proxy (see _TERM_PROXY_BAND).
        _pre_mfi_rescale_ref = rescale
    fig.add_trace(go.Scatter(
        x=months, y=real_hist, mode="lines", line=dict(color=color, width=1.5),
        name=f"{term} years",
    ))
    fig.add_trace(go.Scatter(
        x=[months[-1], *future_months], y=[real_hist[-1], *real_fc],
        mode="lines", line=dict(color=color, width=1.5, dash="dash"),
        name=f"{term}y — Central" if term == 10 else None, showlegend=(term == 10),
    ))
    # Shaded ± range, not named scenario lines — width = the real 2022 shock
    # size (+2.78pp over 33 months, "Over 10 years" band), not a guess, see
    # research/interest_rate_forecast_model_comparison.md. No legend entry:
    # self-explanatory as a range around the central line without needing
    # to read "Upside"/"Downside" text.
    upper = [v + _SHOCK_SIZE_PP for v in real_fc]
    lower = [max(v - _SHOCK_SIZE_PP, 0.5) for v in real_fc]
    fig.add_trace(go.Scatter(
        x=[months[-1], *future_months], y=[real_hist[-1], *lower],
        mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip",
    ))
    fig.add_trace(go.Scatter(
        x=[months[-1], *future_months], y=[real_hist[-1], *upper],
        mode="lines", line=dict(width=0), fill="tonexty", fillcolor=_rgba(color, 0.18),
        showlegend=False, hoverinfo="skip",
    ))
    if term == 10:
        # single "today" star, on the band closest to spanning all terms' anchor date
        fig.add_trace(go.Scatter(
            x=[months[-1]], y=[anchor],
            mode="markers", marker=dict(size=10, color="#d03b3b", symbol="star"),
            name="Today (real rate, per term)",
        ))
    else:
        fig.add_trace(go.Scatter(
            x=[months[-1]], y=[anchor],
            mode="markers", marker=dict(size=10, color="#d03b3b", symbol="star"),
            showlegend=False,
        ))

# ONE single, neutral black line for 1967-2002 — not a colored per-term
# extension (an earlier version tried that and was real, correctly caught
# as misleading: the source has NO term breakdown at all, and per its own
# docstring covers, at best, a 5-year fixation (1982-2002) or an undefined
# mix of "all kinds of interest agreements" (1967-1982) — neither is
# meaningfully close to a 20 or 30-year fixed rate, so implying those
# specific lines have real 1967-2002 ancestry would overstate what this
# data actually is. Rescaled using the "Over 10 years" band's own factor
# (computed once, at term==20 above) purely so it lands at a sensible
# level next to the rescaled colored lines — not a claim that this
# represents any specific term. Connects to real per-term data at 2003,
# when the MFI-Zinsstatistik (with an actual term breakdown) begins.
_over10_first = min(bands["Over 10 years"], key=lambda p: p.month)
_pre_mfi_rescaled = [r * _pre_mfi_rescale_ref for r in _pre_mfi_rates]
fig.add_trace(go.Scatter(
    x=[*_pre_mfi_months, _over10_first.month],
    y=[*_pre_mfi_rescaled, _over10_first.rate * 100 * _pre_mfi_rescale_ref],
    mode="lines", line=dict(color="#1a1a1a", width=2, dash="dot"), opacity=0.75,
    name="1967-2002 (context only)",
))

fig.update_layout(
    yaxis=dict(title="Effective annual rate (%)", dtick=1, showgrid=True, gridcolor="#E5E5E5"),
    height=480,
    xaxis=dict(
        title="Date", dtick="M60", tickformat="%Y", range=[_pre_mfi_months[0], future_months[-1]],
        showgrid=True, gridcolor="#E5E5E5",
    ),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    margin=dict(t=10),
)
st.plotly_chart(fig, use_container_width=True)

st.subheader("Historical stress test: the 2022 rate shock")
st.caption(
    "Not a hypothetical — this is what this exact method would actually have forecast in the past, "
    "against what actually happened. Trend extrapolation has no way to see a coming central-bank "
    "policy shift; this is what that failure mode looks like in real numbers. Shown on the 'Over 10 "
    "years' band — the longest, most investment-relevant real series."
)

stress_pts = bands["Over 10 years"]
months = [pt.month for pt in stress_pts]
values = [pt.rate * 100 for pt in stress_pts]

if months[0] <= _SHOCK_FORECAST_ORIGIN and months[-1] >= _SHOCK_WINDOW_END:
    pre_shock_values = [v for m, v in zip(months, values) if m <= _SHOCK_FORECAST_ORIGIN]
    shock_actual = [(m, v) for m, v in zip(months, values) if _SHOCK_FORECAST_ORIGIN < m <= _SHOCK_WINDOW_END]

    shock_fit = fit_holt(pre_shock_values)
    shock_forecast = forecast(shock_fit, periods_ahead=len(shock_actual))
    shock_months = [m for m, _ in shock_actual]
    shock_actual_values = [v for _, v in shock_actual]
    errors = [a - f for a, f in zip(shock_actual_values, shock_forecast)]
    max_error = max(errors, key=abs)

    stress_fig = go.Figure()
    stress_fig.add_trace(
        go.Scatter(
            x=[m for m in months if m <= _SHOCK_FORECAST_ORIGIN],
            y=pre_shock_values, mode="lines", name="History used for this forecast", line=dict(color="#8a8985", width=2),
        )
    )
    stress_fig.add_trace(
        go.Scatter(
            x=[_SHOCK_FORECAST_ORIGIN, *shock_months], y=[pre_shock_values[-1], *shock_forecast],
            mode="lines", name="What Holt's forecast from Dec 2021", line=dict(color="#eb6834", width=2, dash="dash"),
        )
    )
    stress_fig.add_trace(
        go.Scatter(
            x=[_SHOCK_FORECAST_ORIGIN, *shock_months], y=[pre_shock_values[-1], *shock_actual_values],
            mode="lines", name="What actually happened", line=dict(color="#d03b3b", width=2),
        )
    )
    stress_fig.update_layout(
        yaxis=dict(title="Effective annual rate (%)", dtick=1, showgrid=True, gridcolor="#E5E5E5"),
        height=400,
        xaxis=dict(title="Date", dtick="M12", tickformat="%Y", showgrid=True, gridcolor="#E5E5E5"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        margin=dict(t=10),
    )
    st.plotly_chart(stress_fig, use_container_width=True)
    st.metric("Largest forecast error during the 2022 shock", f"{max_error:+.2f} pp")
else:
    st.info("Not enough history in this band to run the 2022 stress test.")
