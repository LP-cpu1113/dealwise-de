"""Step 1 — Buying Power.

Collects income/expenses/mortgage preferences and shows how much property
the user can safely finance. Calculation lives in core/buying_power.py —
this page is presentation only.

No st.form here: the "add another property" section needs its own
add/remove buttons, which Streamlit doesn't allow inside a form, so the
whole page uses plain reactive widgets with an ordinary "Calculate" button
instead of a form_submit_button.
"""

from __future__ import annotations

import streamlit as st

from config.settings import RENTAL_INCOME_BANK_RECOGNITION
from core.buying_power import calculate_buying_power
from core.models import BuyingPowerInputs, OtherProperty
from core.rate_calibration import get_live_market_offset
from llm.explainer import explain_buying_power
from ui.components import render_explanation_block, render_metric_row
from utils.formatting import format_currency
from utils.session_state import set_buying_power

st.set_page_config(page_title="Buying Power — DealWise", page_icon="🏠", layout="wide")
st.title("Step 1 — Buying Power")
st.caption("How much can you safely finance?")

st.session_state.setdefault("other_property_ids", [])
st.session_state.setdefault("next_property_id", 0)

col1, col2 = st.columns(2)

with col1:
    st.markdown("**Income**")
    net_monthly_salary = st.number_input("Your net monthly salary — after taxes (€)", min_value=0.0, step=100.0)
    gross_monthly_salary = st.number_input(
        "Your gross monthly salary — before taxes (€, optional)",
        min_value=0.0,
        step=100.0,
        help="Only used to show your effective tax/deduction rate below — doesn't affect the buying power numbers.",
    )
    partner_net_salary = st.number_input(
        "Partner net monthly salary — after taxes (€, optional)", min_value=0.0, step=100.0
    )
    partner_gross_salary = st.number_input(
        "Partner gross monthly salary — before taxes (€, optional)", min_value=0.0, step=100.0
    )

    st.markdown("**Monthly expenses**")
    housing_situation = st.selectbox(
        "Where do you currently live?",
        ["Renting", "Own it — paid off", "Own it — still paying a mortgage"],
        help="Just picks which field below is relevant — doesn't affect the calculation by itself.",
    )

    current_rent = 0.0
    current_home_value = 0.0
    current_home_remaining_loan = 0.0
    current_home_loan_payment = 0.0

    if housing_situation == "Renting":
        current_rent = st.number_input(
            "Current rent (€/month)",
            min_value=0.0,
            step=50.0,
            help="What you pay in rent now. Not debt, but it reduces what you can afford until the purchase replaces it.",
        )
        existing_loan_payments = st.number_input(
            "Other existing loan/credit payments (€/month)",
            min_value=0.0,
            step=50.0,
            help="Car loan/leasing, consumer credit (Verbraucherkredit), personal loans, student loans, etc.",
        )
    elif housing_situation == "Own it — still paying a mortgage":
        st.caption(
            "Same idea as an investment property below — value and remaining loan tell you how "
            "much equity is actually unlocked (Nachbeleihung), not just the monthly payment."
        )
        home_col1, home_col2 = st.columns(2)
        with home_col1:
            current_home_value = st.number_input("Current home's market value (€)", min_value=0.0, step=5000.0)
            current_home_remaining_loan = st.number_input("Remaining mortgage balance (€)", min_value=0.0, step=5000.0)
        with home_col2:
            current_home_loan_payment = st.number_input(
                "Monthly mortgage payment (€/month)", min_value=0.0, step=50.0
            )
        existing_loan_payments = st.number_input(
            "Other existing loan/credit payments (€/month)",
            min_value=0.0,
            step=50.0,
            help="Car loan/leasing, consumer credit (Verbraucherkredit), personal loans, student loans, etc. — not the mortgage above.",
        )
    else:
        existing_loan_payments = st.number_input(
            "Existing loan/credit payments (€/month)",
            min_value=0.0,
            step=50.0,
            help="Car loan/leasing, consumer credit (Verbraucherkredit), personal loans, student loans, etc.",
        )
    other_monthly_expenses = st.number_input(
        "Other regular monthly expenses (€/month)",
        min_value=0.0,
        step=50.0,
        help=(
            "Everything a bank's own Haushaltsrechnung would count: food, clothing, electricity/"
            "utilities, transport (fuel, car insurance, upkeep — not a car loan, that's in the field "
            "above), leisure, insurance (health/life/disability), child maintenance/alimony "
            "(Kindesunterhalt, if separated/divorced), and general children's living costs (German "
            "banks typically use a rough guide of ~600-800€ base household living costs, +~200-250€ "
            "per additional adult, +~250€ per child — enter your own real total, not these placeholders)."
        ),
    )
    st.markdown("**Savings**")
    available_savings = st.number_input("Available savings (€)", min_value=0.0, step=1000.0)

with col2:
    st.markdown("**Mortgage parameters**")
    fixed_rate_term_years = st.select_slider(
        "Fixed rate term (years)", options=[10, 15, 20, 25, 30], value=10,
        help="Shorter terms get the lowest rate (see Bank Comparison) and the biggest loan today — but leave more outstanding to refinance later.",
    )
    tilgung_rate = st.number_input(
        "Tilgung rate (%)",
        min_value=1.0,
        max_value=4.0,
        value=1.0,
        step=0.1,
        format="%.1f",
        help="Annual amortization rate, e.g. 2.2%. Starts at the minimum (1.0%), since a lower "
        "Tilgung rate leaves more of each payment for interest, supporting the biggest loan.",
    ) / 100

st.divider()

# ── Other investment properties — right before Calculate, not up top ────────

st.markdown("**Do you own other investment properties?**")
st.caption(
    "Optional — add one entry per property you already own. Value and remaining loan determine "
    "how much equity you can unlock (Nachbeleihung); loan payment counts as an expense; rental "
    f"income counts as extra income, at the {RENTAL_INCOME_BANK_RECOGNITION:.0%} rate banks recognize."
)

for pid in list(st.session_state.other_property_ids):
    with st.expander(f"Property #{pid + 1}", expanded=True):
        prop_col1, prop_col2 = st.columns(2)
        with prop_col1:
            st.number_input("Current market value (€)", min_value=0.0, step=5000.0, key=f"prop_value_{pid}")
            st.number_input("Remaining loan balance (€)", min_value=0.0, step=5000.0, key=f"prop_remaining_{pid}")
        with prop_col2:
            st.number_input("Its monthly loan payment (€/month)", min_value=0.0, step=50.0, key=f"prop_payment_{pid}")
            st.number_input("Its monthly rental income (€/month)", min_value=0.0, step=50.0, key=f"prop_rent_{pid}")
        if st.button("Remove this property", key=f"remove_prop_{pid}"):
            st.session_state.other_property_ids.remove(pid)
            st.rerun()

if st.button("+ Add another property"):
    new_id = st.session_state.next_property_id
    st.session_state.other_property_ids.append(new_id)
    st.session_state.next_property_id += 1
    st.rerun()

st.divider()
submitted = st.button("Calculate my buying power", type="primary")

# ── Result ──────────────────────────────────────────────────────────────────

if submitted:
    other_properties = [
        OtherProperty(
            value=st.session_state.get(f"prop_value_{pid}", 0.0),
            remaining_loan=st.session_state.get(f"prop_remaining_{pid}", 0.0),
            loan_payment=st.session_state.get(f"prop_payment_{pid}", 0.0),
            rental_income=st.session_state.get(f"prop_rent_{pid}", 0.0),
        )
        for pid in st.session_state.other_property_ids
    ]
    if housing_situation == "Own it — still paying a mortgage":
        # No rental_income: you live in it, it's not rented out — but its
        # value/remaining_loan still unlock equity via Nachbeleihung exactly
        # like any other owned property, and its payment is still an expense.
        other_properties.append(
            OtherProperty(
                value=current_home_value,
                remaining_loan=current_home_remaining_loan,
                loan_payment=current_home_loan_payment,
                rental_income=0.0,
            )
        )

    inputs = BuyingPowerInputs(
        net_monthly_salary=net_monthly_salary,
        partner_net_salary=partner_net_salary or None,
        existing_loan_payments=existing_loan_payments,
        current_rent=current_rent,
        other_monthly_expenses=other_monthly_expenses,
        available_savings=available_savings,
        other_properties=other_properties,
        fixed_rate_term_years=fixed_rate_term_years,
        tilgung_rate=tilgung_rate,
    )

    result = calculate_buying_power(inputs)
    set_buying_power(result)

    st.divider()
    render_metric_row({"Bank likely limit (loan)": format_currency(result.bank_likely_limit)})
    st.caption(
        f"Recommended search range: "
        f"{format_currency(result.recommended_search_min)} – {format_currency(result.recommended_search_max)}"
    )
    st.caption(f"Estimated monthly payment for that loan: {format_currency(result.monthly_payment_for_max_loan)}")
    st.caption(
        f"Remaining balance after {result.fixed_rate_term_years}y (what's left to refinance via "
        f"Anschlussfinanzierung): {format_currency(result.remaining_balance_at_refinancing)}"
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
