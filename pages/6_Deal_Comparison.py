"""Phase 2 — Deal Comparison.

Aggregates every property saved from Deal Analysis into one comparison
view. Persisted in SQLite (phase2/portfolio_dashboard/storage.py) — unlike
Steps 1-3's session_state, this survives a browser refresh or app restart
(as long as the DB file's path isn't wiped — see core/db.py's Railway
caveat).

Named "Deal Comparison", not "Portfolio": these are analyzed candidate
listings being compared side by side, not properties you've actually
bought — "portfolio" implies ownership, which isn't what this is.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from core.object_check import check_object
from utils.formatting import format_currency
from utils.session_state import get_buying_power, get_portfolio, remove_from_portfolio, set_object_check

st.set_page_config(page_title="Deal Comparison — DealWise", page_icon="🏠", layout="wide")
st.title("6 — Deal Comparison")
st.caption("Compare every property you've saved from Deal Analysis, side by side.")

portfolio = get_portfolio()

if not portfolio:
    st.info("No properties saved yet. Run Deal Analysis on a listing, then use "
             "\"Add to Comparison\" to add it here.")
    st.page_link("pages/3_Deal_Analysis.py", label="→ Go to Deal Analysis")
    st.stop()

sorted_portfolio = sorted(portfolio, key=lambda entry: entry.deal_analysis.investment_score.total_score, reverse=True)

fig = go.Figure()
fig.add_trace(
    go.Bar(
        x=[entry.label for entry in sorted_portfolio],
        y=[entry.deal_analysis.investment_score.total_score for entry in sorted_portfolio],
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
        for entry in sorted_portfolio
    ]
)

st.subheader("Manage entries")
buying_power = get_buying_power()
for entry in sorted_portfolio:
    col1, col2, col3 = st.columns([5, 2, 1])
    with col1:
        st.write(f"**{entry.label}** — score {entry.deal_analysis.investment_score.total_score:.0f}")
    with col2:
        if st.button("Load into Deal Analysis", key=f"load_{entry.id}"):
            if buying_power is None:
                st.warning("Complete Step 1 — Buying Power first (this listing's own saved analysis used your buying power at the time it was saved, which isn't kept here).")
            else:
                set_object_check(check_object(entry.listing, buying_power))
                st.switch_page("pages/3_Deal_Analysis.py")
    with col3:
        if st.button("Remove", key=f"remove_{entry.id}"):
            remove_from_portfolio(entry.id)
            st.rerun()
