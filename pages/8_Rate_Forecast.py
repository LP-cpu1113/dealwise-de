"""Phase 2 — Mortgage Rate Forecast.

Forecasts one MFI-Zinsstatistik fixation band forward using Holt's linear
trend method, and shows the walk-forward backtest against a naive
random-walk baseline so the forecast isn't taken on faith — see
phase2/rate_forecast/forecasting.py for the method and why it was chosen.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from phase2.mortgage_rates.fetcher import get_rate_history
from phase2.rate_forecast.forecasting import backtest, fit_holt, forecast, forecast_interval

_SHOCK_FORECAST_ORIGIN = date(2021, 12, 1)   # last month before the 2022 ECB hiking cycle began
_SHOCK_WINDOW_END = date(2023, 1, 1)

st.set_page_config(page_title="Rate Forecast — DealWise", page_icon="🏠", layout="wide")
st.title("Mortgage Rate Forecast")
st.caption("Holt's linear trend method on the MFI-Zinsstatistik (2003-present), with a walk-forward backtest.")

st.warning(
    "This is a statistical extrapolation of the recent trend, not a prediction backed by economic "
    "modeling (no ECB policy, inflation, or macro data feeds into it). The backtest below shows "
    "how this method would have performed historically — check it before trusting the forecast."
)

with st.spinner("Loading historical rates..."):
    points, fetched_at = get_rate_history()

bands = {}
for p in points:
    bands.setdefault(p.term_band, []).append(p)

band_choice = st.selectbox("Fixation band", sorted(bands.keys()))
periods_ahead = st.slider("Months to forecast", min_value=3, max_value=24, value=12)

pts_sorted = sorted(bands[band_choice], key=lambda p: p.month)
months = [p.month for p in pts_sorted]
values = [p.rate * 100 for p in pts_sorted]

fit = fit_holt(values)
fc_values = forecast(fit, periods_ahead)
fc_band = forecast_interval(fit, periods_ahead)
bt = backtest(fit, test_window=24)

future_months = pd.date_range(months[-1], periods=periods_ahead + 1, freq="MS")[1:]

fig = go.Figure()
fig.add_trace(go.Scatter(x=months, y=values, mode="lines", name="Historical", line=dict(color="#2a78d6", width=2)))
fig.add_trace(
    go.Scatter(
        x=[months[-1], *future_months], y=[values[-1], *fc_values],
        mode="lines", name="Holt forecast", line=dict(color="#eb6834", width=2, dash="dash"),
    )
)
fig.add_trace(
    go.Scatter(
        x=[*future_months, *future_months[::-1]],
        y=[*(fc_values + fc_band), *(fc_values - fc_band)[::-1]],
        fill="toself", fillcolor="rgba(235,104,52,0.15)", line=dict(color="rgba(0,0,0,0)"),
        name="+/-1 std (backtest residuals)", hoverinfo="skip",
    )
)
fig.update_layout(
    yaxis_title="Effective annual rate (%)", xaxis_title="Date", height=450,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)

st.subheader("Backtest: does this beat just guessing 'same as last month'?")
col1, col2, col3 = st.columns(3)
col1.metric("Holt MAE (24mo backtest)", f"{bt['holt_mae']:.3f} pp")
col2.metric("Naive MAE (24mo backtest)", f"{bt['naive_mae']:.3f} pp")
col3.metric("Holt beats naive?", "Yes" if bt["beats_naive"] else "No")

st.caption(
    f"Fitted parameters: alpha (level smoothing) = {fit.alpha:.2f}, beta (trend smoothing) = {fit.beta:.2f}, "
    f"chosen by grid search minimizing in-sample one-step-ahead squared error."
)

st.table(
    [
        {"Month": m.strftime("%Y-%m"), "Forecast": f"{v:.2f}%", "Range": f"{v - b:.2f}% – {v + b:.2f}%"}
        for m, v, b in zip(future_months, fc_values, fc_band)
    ]
)

st.subheader("Historical stress test: the 2022 rate shock")
st.caption(
    "Not a hypothetical — this is what this exact method would actually have forecast in the past, "
    "against what actually happened. Trend extrapolation has no way to see a coming central-bank "
    "policy shift; this is what that failure mode looks like in real numbers."
)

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
