"""Phase 2 — Historical mortgage rate chart.

Real data, two sources stitched together with an honest seam, not blended
into one falsely-continuous line:
  - 1967-2002: one blended annual rate, Bundesbank "Lange Zeitreihen" (see
    phase2/mortgage_rates/historical_1967.py for the two methodology breaks
    within this range — it's genuinely one series, not four).
  - 2003-present: monthly MFI-Zinsstatistik by fixation band (fetcher.py).

No German statistic, at any point in this history, has ever broken out
15/20/25/30-year fixations separately.
"""

from __future__ import annotations

import statistics

import plotly.graph_objects as go
import streamlit as st

from phase2.bank_comparison.scraper import get_bank_rates
from phase2.mortgage_rates.fetcher import get_rate_history
from phase2.mortgage_rates.historical_1967 import get_pre_mfi_history

st.set_page_config(page_title="Rate History — DealWise", page_icon="🏠", layout="wide")
st.title("Historical Mortgage Rate Chart")
st.caption("German housing loan interest rates, 1967-present — Deutsche Bundesbank.")

st.warning(
    "**Two different sources, stitched at 2003, not one continuous series.** "
    "1967-2002 (gray) is a single blended rate — no term breakdown exists for "
    "that period, and its own definition changes twice within that range (see "
    "the chart caption). 2003-present (color) is the MFI-Zinsstatistik by "
    "fixation band. The two are \"only very limitedly comparable\" per "
    "Bundesbank's own documentation. Also: **no German statistic has ever "
    "broken out 15/20/25/30-year fixations separately** — \"Over 10 years\" "
    "has always been one combined band."
)

with st.spinner("Loading historical rates..."):
    points, fetched_at = get_rate_history()
    pre_mfi_points = get_pre_mfi_history()

with st.spinner("Loading current bank rates for comparison..."):
    bank_rates, bank_scraped_at = get_bank_rates()

st.caption(f"2003-present data last fetched: {fetched_at.strftime('%Y-%m-%d %H:%M UTC')}")

bands = {}
for p in points:
    bands.setdefault(p.term_band, []).append(p)

fig = go.Figure()

pre_mfi_sorted = sorted(pre_mfi_points, key=lambda p: p.month)
fig.add_trace(
    go.Scatter(
        x=[p.month for p in pre_mfi_sorted],
        y=[p.rate * 100 for p in pre_mfi_sorted],
        mode="lines",
        line=dict(color="#4a4a4a", width=2, dash="dot"),
        name="1967-2002 (blended, pre-MFI)",
    )
)

for band, pts in bands.items():
    pts_sorted = sorted(pts, key=lambda p: p.month)
    fig.add_trace(
        go.Scatter(
            x=[p.month for p in pts_sorted],
            y=[p.rate * 100 for p in pts_sorted],
            mode="lines",
            line=dict(width=2),
            name=band,
        )
    )

if bank_rates:
    today_avg = statistics.mean(r.effective_rate for r in bank_rates)
    latest_month = max(p.month for p in points) if points else None
    if latest_month:
        fig.add_trace(
            go.Scatter(
                x=[latest_month],
                y=[today_avg * 100],
                mode="markers+text",
                marker=dict(size=14, color="red", symbol="star"),
                text=["Today (bank comparison avg)"],
                textposition="top center",
                name="Today (bank comparison avg)",
            )
        )

fig.update_layout(
    yaxis_title="Effective annual rate (%)",
    xaxis_title="Date",
    height=500,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)

if bank_rates:
    today_avg = statistics.mean(r.effective_rate for r in bank_rates)
    st.caption(
        f"Red star: average of {len(bank_rates)} rates from the Bank Comparison page "
        f"({today_avg:.2%}) — a real-world cross-check against the official series above, "
        f"not itself part of the Bundesbank data."
    )
