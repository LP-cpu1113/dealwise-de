"""Interest Rate Forecast.

Shows a real, distinct rate today for each of 10/20/30-year fixed terms
(config.settings.ASSUMED_INTEREST_RATES, 80% LTV column — verbatim
verified against Finanztip.de, 2026-07-01), each carried backward and
forward using the closest real MFI-Zinsstatistik band's growth *shape*
(damped-trend Holt's) — not its absolute level, since no German statistic
has ever tracked 20/30-year fixations as separate historical series (only
up to 1yr / 1-5yr / 5-10yr / over 10yr exist). Same rescale-to-a-real-
anchor technique as pages/3_Estimated_Rent_and_History.py.

Forward projection uses forecast_damped(), not plain forecast() — plain
Holt's carries whatever trend was in effect at the end of the series in a
dead straight line forever, which over a 10-30yr horizon reads as an
implausibly aggressive climb (or fall) driven by whatever the last few
years happened to look like (e.g. the 2022 ECB hiking cycle). Damping
decays that trend back toward flat, which is the standard fix — see
phase2/rate_forecast/forecasting.py.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config.settings import ASSUMED_INTEREST_RATES
from phase2.mortgage_rates.fetcher import get_rate_history
from phase2.mortgage_rates.historical_1967 import get_pre_mfi_history
from phase2.rate_forecast.forecasting import backtest, fit_holt, forecast, forecast_damped

_SHOCK_FORECAST_ORIGIN = date(2021, 12, 1)   # last month before the 2022 ECB hiking cycle began
_SHOCK_WINDOW_END = date(2023, 1, 1)

# Which real MFI band's growth shape backs each fixed term — 10y sits right
# at the 5-10/over-10 boundary so it uses the shorter band; 20/30y have no
# distinct official series at all, so they share the one real long-term
# band ("Over 10 years"), just anchored to their own real rate today.
_TERM_PROXY_BAND = {10: "5-10 years", 20: "Over 10 years", 30: "Over 10 years"}
_TERM_COLORS = {10: "#2a78d6", 20: "#c0562e", 30: "#c9a227"}

st.set_page_config(page_title="Interest Rate Forecast — DealWise", page_icon="🏠", layout="wide")
st.title("Interest Rate Forecast")
st.caption("Real rate today per fixed term, projected using the closest real historical growth trend.")

st.warning(
    "No German statistic has ever tracked 20/30-year fixed mortgage rates as separate historical "
    "series — only up to 1yr / 1-5yr / 5-10yr / over-10yr bands exist. So each line below is anchored "
    "to a **real, distinct rate today** for that exact term (Finanztip.de, verbatim-verified) and carried "
    "backward/forward using the closest real band's **growth shape** (damped-trend Holt's), not that "
    "band's own absolute level — otherwise every long-term line would incorrectly collapse into one."
)

with st.spinner("Loading historical rates..."):
    points, fetched_at = get_rate_history()

bands: dict[str, list] = {}
for p in points:
    bands.setdefault(p.term_band, []).append(p)
for band in bands:
    bands[band] = sorted(bands[band], key=lambda pt: pt.month)

years_ahead = st.slider("Years to forecast", min_value=1, max_value=30, value=10)
periods_ahead = years_ahead * 12

today_year_month = date.today()

pre_mfi_points = sorted(get_pre_mfi_history(), key=lambda p: p.month)

fig = go.Figure()
fig.add_trace(go.Scatter(
    x=[p.month for p in pre_mfi_points], y=[p.rate * 100 for p in pre_mfi_points],
    mode="lines", name="1967-2002 (blended, pre-MFI, no term breakdown)",
    line=dict(color="#8a8985", width=1.5, dash="dot"),
))
for term, proxy_band in _TERM_PROXY_BAND.items():
    pts = bands[proxy_band]
    months = [pt.month for pt in pts]
    rates = [pt.rate * 100 for pt in pts]

    fit = fit_holt(rates)
    fc_rates = forecast_damped(fit, periods_ahead)
    future_months = pd.date_range(months[-1], periods=periods_ahead + 1, freq="MS")[1:]

    anchor = ASSUMED_INTEREST_RATES[term][80] * 100
    rescale = anchor / rates[-1]
    real_hist = [r * rescale for r in rates]
    real_fc = [r * rescale for r in fc_rates]

    color = _TERM_COLORS[term]
    fig.add_trace(go.Scatter(
        x=months, y=real_hist, mode="lines", line=dict(color=color, width=1.5),
        name=f"{term} years",
    ))
    fig.add_trace(go.Scatter(
        x=[months[-1], *future_months], y=[real_hist[-1], *real_fc],
        mode="lines", line=dict(color=color, width=1.5, dash="dash"), showlegend=False,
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

fig.update_layout(
    yaxis_title="Effective annual rate (%)", xaxis_title="Date", height=480,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)
st.caption(
    "Grey dotted line: Germany's actual recorded mortgage rate back to 1967 (Bundesbank), shown as-is "
    "for context — one blended rate, no term breakdown, not rescaled. Colored solid = real per-term "
    "historical shape from 2003 (rescaled to today's real rate for that term). Dashed = damped-trend "
    "Holt forecast, same rescaling — the trend decays toward flat over the horizon instead of "
    "continuing a recent move (e.g. the 2022 hiking cycle) in a straight line forever. Red stars = "
    "today's real, distinct rate per term (config.settings.ASSUMED_INTEREST_RATES, 80% LTV column). "
    "This is a statistical trend extrapolation, not a prediction backed by economic modeling (no ECB "
    "policy, inflation, or macro data feeds into it)."
)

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
        yaxis_title="Effective annual rate (%)", xaxis_title="Date", height=400,
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    st.plotly_chart(stress_fig, use_container_width=True)
    st.metric("Largest forecast error during the 2022 shock", f"{max_error:+.2f} pp")
else:
    st.info("Not enough history in this band to run the 2022 stress test.")
