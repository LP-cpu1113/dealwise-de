"""Step 3 — Deal Analysis.

Full investment breakdown: Investment Score (0-100, transparent), bankability,
monthly cash flow, year-1 tax estimate, 10-year equity, break-even rent, and
refinancing risk. Calculation lives in core/deal_analysis.py.
"""

from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from core.deal_analysis import analyze_deal
from core.rate_calibration import get_live_market_offset
from llm.explainer import explain_deal_analysis
from phase2.portfolio_dashboard.models import PortfolioEntry
from scraping.rent_comps import estimate_rent
from ui.components import (
    render_explanation_block,
    render_metric_row,
    render_score_breakdown,
    render_score_gauge,
)
from utils.formatting import format_currency
from utils.session_state import add_to_portfolio, get_buying_power, get_object_check, set_deal_analysis

st.set_page_config(page_title="Deal Analysis — DealWise", page_icon="🏠", layout="wide")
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
set_deal_analysis(result)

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

purchase_price = object_check.listing.purchase_price or 0.0
loan_ratio = (result.loan_amount / purchase_price) if purchase_price else 0.0

st.caption(
    f"**Bankability (LTV) — {result.bankability_ltv_tier}%:** the loan you need "
    f"({format_currency(result.loan_amount)}) is {loan_ratio:.0%} of the {format_currency(purchase_price)} "
    f"purchase price. Banks price mortgages in tiers of 80/90/100/110% LTV — the higher the tier, the "
    f"higher the interest rate you're offered (yours: {result.interest_rate:.2%})."
)
st.caption(
    f"**Monthly cash flow — {format_currency(result.monthly_cash_flow)}:** rent "
    f"{format_currency(result.monthly_rent)} minus mortgage payment {format_currency(result.monthly_mortgage_payment)} "
    f"(loan × (Tilgung {buying_power.tilgung_rate:.1%} + interest {result.interest_rate:.2%}) ÷ 12), your net "
    f"share of Hausgeld {format_currency(result.hausgeld_net_monthly)} (the WEG fee is "
    f"{format_currency(result.hausgeld_monthly)}, but the tenant reimburses most of it via Nebenkosten — "
    f"see Tax Module), and insurance {format_currency(result.insurance_monthly)}. Negative means you'd top "
    f"this up from savings every month; positive means the property covers itself and more."
)
st.caption(
    f"**Tax estimate (year 1) — {format_currency(result.tax_estimate_year1)}:** annual rental income "
    f"{format_currency(result.monthly_rent * 12)} minus deductible costs for the year — building "
    f"depreciation (AfA — a tax-only paper deduction for a building's wear over time; no cash actually "
    f"leaves your account for it) {format_currency(result.afa_year1)}, mortgage interest "
    f"{format_currency(result.mortgage_interest_year1)}, plus your net Hausgeld share and insurance. "
    f"Negative = a tax loss you can offset against other income (a tax shield); positive = taxable "
    f"rental profit."
)
st.caption(
    f"**Equity after 10 years — {format_currency(result.equity_after_10_years)}:** purchase price "
    f"{format_currency(purchase_price)} minus the loan balance still outstanding after 10 years of paying "
    f"down principal (Tilgung) at the current rate. Assumes the property's value stays flat — a "
    f"deliberately conservative estimate that ignores any price appreciation."
)
st.caption(
    f"**Break-even rent — {format_currency(result.break_even_rent)}:** the minimum monthly rent that "
    f"covers mortgage payment + your net Hausgeld share + insurance with nothing left over. Compare it to "
    f"the {format_currency(result.monthly_rent)}/month rent used in this analysis — the gap between the "
    f"two is your monthly cash flow above."
)
st.caption(
    f"**Refinancing risk — {result.refinancing_risk}:** based on your {buying_power.fixed_rate_term_years}-year "
    f"fixed-rate term (Sollzinsbindung) — a shorter term means more exposure to rate changes when it ends — "
    f"and financing at the {result.bankability_ltv_tier}% LTV tier — the higher the tier, the thinner your "
    f"equity cushion at refinancing (Anschlussfinanzierung). If your Tilgung rate is high enough to fully "
    f"repay the loan before the fixed term ends, this is always \"low\" instead — there's nothing left to "
    f"refinance, so the LTV tier stops mattering."
)

try:
    render_explanation_block(explain_deal_analysis(result))
except Exception:
    st.caption("AI explanation unavailable right now — the numbers above are still accurate.")

st.divider()
st.subheader("Save for Comparison")
with st.form("save_to_portfolio_form"):
    default_label = object_check.listing.location or f"€{format_currency(object_check.listing.purchase_price or 0)} listing"
    label = st.text_input("Name this property", value=default_label)
    save_clicked = st.form_submit_button("Add to Comparison")

if save_clicked:
    add_to_portfolio(
        PortfolioEntry(
            label=label,
            added_at=datetime.now(timezone.utc),
            listing=object_check.listing,
            deal_analysis=result,
        )
    )
    st.success(f"Added \"{label}\" to Deal Comparison.")
    st.page_link("pages/7_Deal_Comparison.py", label="→ View Deal Comparison")
