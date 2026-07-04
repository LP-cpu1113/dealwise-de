"""Step 1 — Buying Power.

Collects income/expenses/mortgage preferences and shows how much property
the user can safely finance. Calculation lives in core/buying_power.py —
this page is presentation only.
"""

from __future__ import annotations

import streamlit as st

from config.settings import RENTAL_INCOME_BANK_RECOGNITION
from core.buying_power import calculate_buying_power
from core.models import BuyingPowerInputs
from core.rate_calibration import get_live_market_offset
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
        st.markdown("**Income**")
        net_monthly_salary = st.number_input("Your net monthly salary (€)", min_value=0.0, step=100.0)
        gross_monthly_salary = st.number_input(
            "Your gross monthly salary (€, optional)",
            min_value=0.0,
            step=100.0,
            help="Only used to show your effective tax/deduction rate below — doesn't affect the buying power numbers.",
        )
        partner_net_salary = st.number_input("Partner net monthly salary (€, optional)", min_value=0.0, step=100.0)
        partner_gross_salary = st.number_input("Partner gross monthly salary (€, optional)", min_value=0.0, step=100.0)

        st.markdown("**Monthly expenses**")
        existing_loan_payments = st.number_input(
            "Existing loan payments (€/month)",
            min_value=0.0,
            step=50.0,
            help="Car loans, personal loans, student loans, and any other credit you're already paying off.",
        )
        other_monthly_expenses = st.number_input(
            "Other regular monthly expenses (€/month)",
            min_value=0.0,
            step=50.0,
            help=(
                "Everything else that reduces what's left for a mortgage payment: insurance "
                "(Versicherungen), subscriptions, typical living costs, transport/car costs, etc."
            ),
        )
        available_savings = st.number_input("Available savings (€)", min_value=0.0, step=1000.0)

    with col2:
        st.markdown("**Mortgage parameters**")
        fixed_rate_term_years = st.select_slider("Fixed rate term (years)", options=[10, 15, 20, 25, 30])
        tilgung_rate = st.number_input(
            "Tilgung rate (%)",
            min_value=1.0,
            max_value=4.0,
            value=2.0,
            step=0.1,
            format="%.1f",
            help="Annual amortization rate, e.g. 2.2%.",
        ) / 100

    with st.expander("Do you own another investment property? (optional — skip if not)"):
        st.caption(
            "Fill this in only if you already own another property. Its value and remaining loan "
            "determine how much equity you can unlock (Nachbeleihung); its loan payment counts as "
            "an expense above; its rental income counts as extra recognized income."
        )
        prop_col1, prop_col2 = st.columns(2)
        with prop_col1:
            other_property_value = st.number_input("Current market value (€)", min_value=0.0, step=5000.0)
            other_property_remaining_loan = st.number_input("Remaining loan balance (€)", min_value=0.0, step=5000.0)
        with prop_col2:
            other_property_loan_payment = st.number_input(
                "Its monthly loan payment (€/month)", min_value=0.0, step=50.0,
                help="Counts as a monthly expense above, reducing what's left for a new mortgage.",
            )
            other_property_rental_income = st.number_input(
                "Its monthly rental income (€/month)", min_value=0.0, step=50.0,
                help=f"Counts as extra income, at the {RENTAL_INCOME_BANK_RECOGNITION:.0%} rate banks typically recognize.",
            )

    submitted = st.form_submit_button("Calculate my buying power", type="primary")

# ── Result ──────────────────────────────────────────────────────────────────

if submitted:
    inputs = BuyingPowerInputs(
        net_monthly_salary=net_monthly_salary,
        partner_net_salary=partner_net_salary or None,
        existing_loan_payments=existing_loan_payments,
        other_monthly_expenses=other_monthly_expenses,
        available_savings=available_savings,
        other_property_value=other_property_value,
        other_property_remaining_loan=other_property_remaining_loan,
        other_property_loan_payment=other_property_loan_payment,
        other_property_rental_income=other_property_rental_income,
        fixed_rate_term_years=fixed_rate_term_years,
        tilgung_rate=tilgung_rate,
    )

    result = calculate_buying_power(inputs)
    set_buying_power(result)

    st.divider()
    render_metric_row(
        {
            "Bank likely limit (loan)": format_currency(result.bank_likely_limit),
            "Max safe price (loan + equity)": format_currency(result.max_safe_price),
        }
    )
    st.caption(
        f"Recommended search range: "
        f"{format_currency(result.recommended_search_min)} – {format_currency(result.recommended_search_max)}"
    )

    st.markdown("###### Smaller details behind the numbers above")
    detail_col1, detail_col2, detail_col3 = st.columns(3)
    detail_col1.metric("Max affordable monthly payment", format_currency(result.max_affordable_monthly_payment))
    detail_col2.metric("Total monthly expenses counted", format_currency(result.total_monthly_expenses))
    detail_col3.metric(
        f"Remaining balance after {result.fixed_rate_term_years}y",
        format_currency(result.remaining_balance_at_refinancing),
        help="What's left to refinance (Anschlussfinanzierung) once the fixed-rate term ends, at whatever rate is available then.",
    )

    live_offset = get_live_market_offset()
    if live_offset is not None:
        st.caption(
            f"Mortgage rate calibrated against live Bank Comparison data: "
            f"{'+' if live_offset >= 0 else ''}{live_offset:.2%} vs. the static reference table."
        )
    else:
        st.caption("Mortgage rate: static reference table (no live Bank Comparison data available right now).")

    total_gross = gross_monthly_salary + partner_gross_salary
    total_net = net_monthly_salary + partner_net_salary
    if total_gross > 0:
        if total_gross >= total_net:
            effective_tax_rate = 1 - total_net / total_gross
            st.caption(
                f"Effective tax/deduction rate: **{effective_tax_rate:.1%}** "
                f"({format_currency(total_net)} net / {format_currency(total_gross)} gross, combined monthly)"
            )
        else:
            st.caption("Gross salary entered is lower than net — check your numbers to see the effective tax rate.")

    try:
        render_explanation_block(explain_buying_power(result))
    except Exception:
        st.caption("AI explanation unavailable right now — your numbers above are still accurate.")

    st.page_link("pages/2_Object_Check.py", label="Next → Object Check")
