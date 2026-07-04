"""Phase 2 — Mortgage Rate Forecast.

Forecasts one MFI-Zinsstatistik fixation band forward using Holt's linear
trend method, and shows the walk-forward backtest against a naive
random-walk baseline so the forecast isn't taken on faith — see
phase2/rate_forecast/forecasting.py for the method and why it was chosen.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from phase2.mortgage_rates.fetcher import get_rate_history
from phase2.rate_forecast.forecasting import backtest, fit_holt, forecast, forecast_interval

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
