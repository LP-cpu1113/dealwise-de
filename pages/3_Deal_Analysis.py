"""Step 3 — Deal Analysis.

Full investment breakdown: Investment Score (0-100, transparent), bankability,
monthly cash flow, year-1 tax estimate, 10-year equity, break-even rent, and
refinancing risk. Calculation lives in core/deal_analysis.py.
"""

from __future__ import annotations

import streamlit as st

from core.deal_analysis import analyze_deal
from core.rate_calibration import get_live_market_offset
from llm.explainer import explain_deal_analysis
from scraping.rent_comps import estimate_rent
from ui.components import (
    render_explanation_block,
    render_metric_row,
    render_score_breakdown,
    render_score_gauge,
)
from utils.formatting import format_currency
from utils.session_state import get_buying_power, get_object_check

st.title("Step 3 — Deal Analysis")
st.caption("The full picture: score, cash flow, tax, equity, and risk.")

buying_power = get_buying_power()
object_check = get_object_check()

if buying_power is None or object_check is None:
    st.warning("Complete Step 1 and Step 2 first.")
    st.page_link("pages/1_Buying_Power.py", label="← Go to Buying Power")
    st.page_link("pages/2_Object_Check.py", label="← Go to Object Check")
    st.stop()

# ── Analysis ──────────────────────────────────────────────────────────────────

with st.spinner("Looking up comparable rentals nearby..."):
    monthly_rent, rent_source = estimate_rent(object_check.listing)

result = analyze_deal(object_check.listing, object_check, buying_power, monthly_rent=monthly_rent)

st.divider()
st.caption(f"Rent used in this analysis: {format_currency(monthly_rent or 0)}/month, based on {rent_source}.")

live_offset = get_live_market_offset()
if live_offset is not None:
    st.caption(
        f"Mortgage rate calibrated against live Bank Comparison data: "
        f"{'+' if live_offset >= 0 else ''}{live_offset:.2%} vs. the static reference table "
        f"(used rate: {result.interest_rate:.2%})."
    )
else:
    st.caption(f"Mortgage rate: static reference table, no live data available (used rate: {result.interest_rate:.2%}).")

# Investment Score — always shown with its full breakdown, never a black box
st.subheader("Investment Score")
render_score_gauge(result.investment_score.total_score)
render_score_breakdown(
    {
        "Cash Flow": result.investment_score.cash_flow_score,
        "Financing": result.investment_score.financing_score,
        "Tax Efficiency": result.investment_score.tax_efficiency_score,
        "Risk": result.investment_score.risk_score,
        "Deal Quality": result.investment_score.deal_quality_score,
    }
)

st.subheader("Key metrics")
render_metric_row(
    {
        "Bankability (LTV)": f"{result.bankability_ltv_tier}%",
        "Monthly cash flow": format_currency(result.monthly_cash_flow),
        "Tax estimate (year 1)": format_currency(result.tax_estimate_year1),
        "Equity after 10 years": format_currency(result.equity_after_10_years),
        "Break-even rent": format_currency(result.break_even_rent),
        "Refinancing risk": result.refinancing_risk,
    }
)

try:
    render_explanation_block(explain_deal_analysis(result))
except Exception:
    st.caption("AI explanation unavailable right now — the numbers above are still accurate.")
