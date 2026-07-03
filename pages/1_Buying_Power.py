"""Step 1 — Buying Power.

Collects income/savings/mortgage preferences and shows how much property
the user can safely finance. Calculation lives in core/buying_power.py —
this page is presentation only.
"""

from __future__ import annotations

import streamlit as st

from core.buying_power import calculate_buying_power
from core.models import BuyingPowerInputs
from llm.explainer import explain_buying_power
from ui.components import render_explanation_block, render_metric_row
from utils.formatting import format_currency
from utils.session_state import set_buying_power

st.title("Step 1 — Buying Power")
st.caption("How much can you safely finance?")

# ── Input form ──────────────────────────────────────────────────────────────

with st.form("buying_power_form"):
    col1, col2 = st.columns(2)

    with col1:
        net_monthly_salary = st.number_input("Your net monthly salary (€)", min_value=0.0, step=100.0)
        partner_net_salary = st.number_input("Partner net monthly salary (€, optional)", min_value=0.0, step=100.0)
        existing_loan_payments = st.number_input("Existing loan payments per month (€)", min_value=0.0, step=50.0)
        available_savings = st.number_input("Available savings (€)", min_value=0.0, step=1000.0)

    with col2:
        max_monthly_topup = st.select_slider("Max monthly top-up you're willing to pay", options=[0, 200, 500])
        fixed_rate_term_years = st.select_slider("Fixed rate term (years)", options=[10, 15, 20, 25, 30])
        tilgung_rate = st.select_slider("Tilgung rate", options=[0.01, 0.02, 0.03], format_func=lambda r: f"{r:.0%}")

    submitted = st.form_submit_button("Calculate my buying power", type="primary")

# ── Result ──────────────────────────────────────────────────────────────────

if submitted:
    inputs = BuyingPowerInputs(
        net_monthly_salary=net_monthly_salary,
        partner_net_salary=partner_net_salary or None,
        existing_loan_payments=existing_loan_payments,
        available_savings=available_savings,
        max_monthly_topup=max_monthly_topup,
        fixed_rate_term_years=fixed_rate_term_years,
        tilgung_rate=tilgung_rate,
    )

    result = calculate_buying_power(inputs)
    set_buying_power(result)

    st.divider()
    render_metric_row(
        {
            "Max safe price": format_currency(result.max_safe_price),
            "Aggressive limit": format_currency(result.aggressive_limit),
            "Bank likely limit": format_currency(result.bank_likely_limit),
        }
    )
    st.caption(
        f"Recommended search range: "
        f"{format_currency(result.recommended_search_min)} – {format_currency(result.recommended_search_max)}"
    )

    try:
        render_explanation_block(explain_buying_power(result))
    except Exception:
        st.caption("AI explanation unavailable right now — your numbers above are still accurate.")

    st.page_link("pages/2_Object_Check.py", label="Next → Object Check")
