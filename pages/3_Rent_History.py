"""Rent History & Forecast for the current listing.

Combines Berlin's real Mietspiegel rent history (phase2/rent_history) with
this specific listing's current rent estimate (the same estimate Step 3
uses via scraping/rent_comps.py), then extrapolates forward with Holt's
linear trend method — reused as-is from phase2/rate_forecast, already used
for the mortgage rate forecast (pages/9_Rate_Forecast.py). See
phase2/rent_history/historical.py for why this only covers Berlin so far.
"""

from __future__ import annotations

from datetime import date

import plotly.graph_objects as go
import streamlit as st

from phase2.rate_forecast.forecasting import fit_holt, forecast, forecast_interval
from phase2.rent_history.historical import ROOM_COUNT_MEAN_SQM, get_berlin_history
from scraping.rent_comps import estimate_rent
from utils.formatting import format_currency
from utils.session_state import get_object_check

st.set_page_config(page_title="Rent History — DealWise", page_icon="🏠", layout="wide")
st.title("Rent History & Forecast")
st.caption("How rent for this specific listing has developed, and a statistical trend extrapolation forward.")

object_check = get_object_check()
if object_check is None:
    st.warning("Complete Step 2 — Object Check first.")
    st.page_link("pages/2_Object_Check.py", label="← Go to Object Check")
    st.stop()

listing = object_check.listing

with st.spinner("Estimating current rent for this listing..."):
    current_rent, current_source = estimate_rent(listing)

st.metric("Estimated rent for this listing today", f"{format_currency(current_rent or 0)}/month")
st.caption(f"Based on {current_source}.")

if (listing.bundesland or "").strip().lower() != "berlin":
    st.info(
        "A sourced, multi-decade rent history currently only exists for Berlin (the Senate's own "
        f"Mietspiegel) — no equivalent free series exists yet for {listing.bundesland or 'this Bundesland'}. "
        "Showing the current estimate above only."
    )
    st.stop()

if not listing.living_area_sqm:
    st.info("Living area is unknown for this listing, so the history below can't be scaled to €/month — showing only the current estimate above.")
    st.stop()

st.warning(
    "The historical (blue) line is Berlin's **Mietspiegelmiete** — the blended average across *all* "
    "existing tenancies, including old, Mietpreisbremse-capped contracts. It's shown for context, but the "
    "forecast (orange) does **not** start from that line's own level — it starts from *this listing's* "
    "actual estimated rent today (red star), and projects forward using the Mietspiegel's **growth rate**, "
    "not its absolute level. New leases are consistently priced above the existing-tenancy blend, so "
    "anchoring the forecast to the Mietspiegel's own number would understate what you'd actually collect."
)

history = get_berlin_history()
years = [p.year for p in history]
eur_per_sqm = [p.eur_per_sqm for p in history]
living_area = listing.living_area_sqm
today_year = date.today().year

years_ahead = st.slider("Years to forecast", min_value=1, max_value=15, value=10)

fit = fit_holt(eur_per_sqm)
fc_values = forecast(fit, years_ahead)
fc_band = forecast_interval(fit, years_ahead)
future_years = [years[-1] + h for h in range(1, years_ahead + 1)]

hist_eur_month = [v * living_area for v in eur_per_sqm]

# Anchor the forecast to *this listing's actual current rent*, carried
# forward using the Mietspiegel's relative growth (fc_values / last known
# point) — not the Mietspiegel's own absolute level. Otherwise the
# forecast would jump onto the lower Bestandsmiete-blended baseline and
# look like a rent *drop*, when it's really just a different measure.
anchor = current_rent if current_rent else hist_eur_month[-1]
growth_vs_last = [v / eur_per_sqm[-1] for v in fc_values]
band_growth = [b / eur_per_sqm[-1] for b in fc_band]
fc_eur_month = [anchor * g for g in growth_vs_last]
fc_upper = [anchor * (g + bg) for g, bg in zip(growth_vs_last, band_growth)]
fc_lower = [anchor * (g - bg) for g, bg in zip(growth_vs_last, band_growth)]

st.subheader(f"Predicted rent for this listing in {future_years[-1]} ({years_ahead} years out)")
col_low, col_mid, col_high = st.columns(3)
col_low.metric("Conservative", f"{format_currency(fc_lower[-1])}/month")
col_mid.metric("Expected", f"{format_currency(fc_eur_month[-1])}/month")
col_high.metric("Optimistic", f"{format_currency(fc_upper[-1])}/month")

fig = go.Figure()
fig.add_trace(go.Scatter(
    x=years, y=hist_eur_month, mode="lines", name="Historical (Berlin Mietspiegel, this listing's size)",
    line=dict(color="#2a78d6", width=1.5),
))
for label, mean_sqm in ROOM_COUNT_MEAN_SQM.items():
    fig.add_trace(go.Scatter(
        x=years, y=[v * mean_sqm for v in eur_per_sqm], mode="lines",
        name=f"Reference: typical {label}", line=dict(color="#8a8985", width=1, dash="dot"), opacity=0.5,
    ))
fig.add_trace(go.Scatter(
    x=[today_year, *future_years], y=[anchor, *fc_eur_month],
    mode="lines", name="Expected (Holt forecast)", line=dict(color="#eb6834", width=1.5, dash="dash"),
))
fig.add_trace(go.Scatter(
    x=[today_year, *future_years], y=[anchor, *fc_upper],
    mode="lines", name="Optimistic (±1 std, backtest)",
    line=dict(color="#eb6834", width=1, dash="dot"), opacity=0.6,
))
fig.add_trace(go.Scatter(
    x=[today_year, *future_years], y=[anchor, *fc_lower],
    mode="lines", name="Conservative (±1 std, backtest)",
    line=dict(color="#eb6834", width=1, dash="dot"), opacity=0.6,
))
if current_rent:
    fig.add_trace(go.Scatter(
        x=[today_year], y=[current_rent],
        mode="markers", marker=dict(size=10, color="#d03b3b", symbol="star"),
        name="This listing, today (new-tenancy estimate)",
    ))
fig.update_layout(
    yaxis_title="€/month", xaxis_title="Year", height=480,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)
st.caption(
    "Grey dotted lines: what a typical 1/2/3-room Berlin apartment cost historically (Mietspiegel × "
    "Destatis Mikrozensus average size for that room count) — reference only, not this listing."
)

st.caption(
    f"Fitted on {len(history)} Mietspiegel data points ({years[0]}-{years[-1]}, ~2 years apart) using Holt's "
    "linear trend method — the same method used for the mortgage rate forecast (see pages/9_Rate_Forecast.py). "
    "With this few points and no macro inputs (interest rates, wages, construction supply), treat this as a "
    "trend extrapolation, not a prediction."
)
