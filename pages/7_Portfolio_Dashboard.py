"""Phase 2 — Portfolio Dashboard.

Aggregates every property saved from Step 3 (Deal Analysis) into one
comparison view — session-only, like the rest of the app's state (see
utils/session_state.py; nothing here survives a browser refresh yet).
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from utils.formatting import format_currency
from utils.session_state import get_portfolio, remove_from_portfolio

st.title("Portfolio Dashboard")
st.caption("Compare every property you've saved from Step 3 — Deal Analysis.")

st.info(
    "Session-only: this list lives in memory for the current browser session, same as every "
    "other step in this app. Refreshing or closing the tab clears it — there's no database yet."
)

portfolio = get_portfolio()

if not portfolio:
    st.info("No properties saved yet. Run Step 3 — Deal Analysis on a listing, then use "
             "\"Save to Portfolio\" to add it here.")
    st.page_link("pages/3_Deal_Analysis.py", label="→ Go to Deal Analysis")
    st.stop()

sorted_portfolio = sorted(
    enumerate(portfolio), key=lambda pair: pair[1].deal_analysis.investment_score.total_score, reverse=True
)

fig = go.Figure()
fig.add_trace(
    go.Bar(
        x=[entry.label for _, entry in sorted_portfolio],
        y=[entry.deal_analysis.investment_score.total_score for _, entry in sorted_portfolio],
        marker=dict(color="#2a78d6"),
    )
)
fig.update_layout(
    yaxis_title="Investment Score (0-100)",
    xaxis_title="Property",
    height=380,
    showlegend=False,
)
st.plotly_chart(fig, use_container_width=True)

st.table(
    [
        {
            "Property": entry.label,
            "Purchase price": format_currency(entry.listing.purchase_price or 0),
            "Investment score": f"{entry.deal_analysis.investment_score.total_score:.0f}",
            "Monthly cash flow": format_currency(entry.deal_analysis.monthly_cash_flow),
            "Bankability (LTV)": f"{entry.deal_analysis.bankability_ltv_tier}%",
            "Refinancing risk": entry.deal_analysis.refinancing_risk,
            "Added": entry.added_at.strftime("%Y-%m-%d %H:%M"),
        }
        for _, entry in sorted_portfolio
    ]
)

st.subheader("Manage entries")
for original_index, entry in sorted_portfolio:
    col1, col2 = st.columns([5, 1])
    with col1:
        st.write(f"**{entry.label}** — score {entry.deal_analysis.investment_score.total_score:.0f}")
    with col2:
        if st.button("Remove", key=f"remove_{original_index}"):
            remove_from_portfolio(original_index)
            st.rerun()
