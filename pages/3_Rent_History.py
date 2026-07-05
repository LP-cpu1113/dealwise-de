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

from phase2.rate_forecast.forecasting import fit_holt, forecast
from phase2.rent_history.historical import ROOM_COUNT_SQM_RANGE, get_berlin_history
from scraping.rent_comps import estimate_rent
from utils.formatting import format_currency
from utils.session_state import get_object_check

_ROOM_COLORS = {"1 room": "#2a78d6", "2 rooms": "#3fa66e", "3 rooms": "#c0562e"}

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
    "Each band below is Berlin's **Mietspiegelmiete** (the blended average across *all* existing "
    "tenancies, including old, Mietpreisbremse-capped contracts) scaled by how large a 1/2/3-room "
    "apartment typically is (Destatis Mikrozensus 2022) — the band width is that real size range, not a "
    "statistical guess. The red star is *this listing's* own estimated **new-tenancy** rent, which sits "
    "above these bands — new leases are consistently priced above the existing-tenancy blend."
)

history = get_berlin_history()
years = [p.year for p in history]
eur_per_sqm = [p.eur_per_sqm for p in history]
today_year = date.today().year

years_ahead = st.slider("Years to forecast", min_value=1, max_value=30, value=10)

fit = fit_holt(eur_per_sqm)
fc_values = forecast(fit, years_ahead)
future_years = [years[-1] + h for h in range(1, years_ahead + 1)]
all_years = [*years, *future_years]
all_eur_per_sqm = [*eur_per_sqm, *fc_values]

fig = go.Figure()
for label, (min_sqm, max_sqm) in ROOM_COUNT_SQM_RANGE.items():
    color = _ROOM_COLORS[label]
    band_min = [v * min_sqm for v in all_eur_per_sqm]
    band_max = [v * max_sqm for v in all_eur_per_sqm]
    fig.add_trace(go.Scatter(
        x=[*all_years, *all_years[::-1]], y=[*band_max, *band_min[::-1]],
        fill="toself", fillcolor=color, opacity=0.18, line=dict(color="rgba(0,0,0,0)"),
        name=label, hoverinfo="skip",
    ))
    fig.add_trace(go.Scatter(
        x=years, y=[v * (min_sqm + max_sqm) / 2 for v in eur_per_sqm], mode="lines",
        line=dict(color=color, width=1.5), showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=[years[-1], *future_years], y=[eur_per_sqm[-1] * (min_sqm + max_sqm) / 2, *[v * (min_sqm + max_sqm) / 2 for v in fc_values]],
        mode="lines", line=dict(color=color, width=1.5, dash="dash"), showlegend=False,
    ))
if current_rent:
    fig.add_trace(go.Scatter(
        x=[today_year], y=[current_rent],
        mode="markers", marker=dict(size=11, color="#d03b3b", symbol="star"),
        name="This listing, today (new-tenancy estimate)",
    ))
fig.update_layout(
    yaxis_title="€/month", xaxis_title="Year", height=480,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)
st.caption(
    "Solid = historical (Mietspiegel). Dashed = Holt forecast. Band width = the real 1-std living-area "
    f"range for that room count (Destatis Mikrozensus 2022), not a statistical confidence interval. "
    f"Fitted on {len(history)} Mietspiegel data points ({years[0]}-{years[-1]}, ~2 years apart) — see "
    "pages/9_Rate_Forecast.py for the same Holt's-method backtest on mortgage rates. With this few points "
    "and no macro inputs (interest rates, wages, construction supply), treat this as a trend "
    "extrapolation, not a prediction."
)
