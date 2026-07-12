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
from utils.persistence import load_form_state, save_form_state
from utils.session_state import get_buying_power, set_buying_power

_PAGE_KEY = "buying_power_form"
_STATIC_FORM_KEYS = [
    "net_monthly_salary", "partner_net_salary",
    "housing_situation", "current_rent", "existing_loan_payments", "current_home_value",
    "current_home_remaining_loan", "current_home_loan_payment", "available_savings",
    "fixed_rate_term_years", "tilgung_rate_pct",
]

st.title("1 — Buying Power")
st.caption("How much can you safely finance?")

# Restore from disk before any widget is created, so a server restart (which
# wipes st.session_state entirely) doesn't force re-entering everything —
# only applies on a genuinely fresh session (setdefault: never clobbers a
# value already set within the current session).
for _k, _v in load_form_state(_PAGE_KEY).items():
    st.session_state.setdefault(_k, _v)

st.session_state.setdefault("other_property_ids", [])
st.session_state.setdefault("next_property_id", 0)

st.markdown("**Income**")
net_monthly_salary = st.number_input(
    "Your net monthly salary — after taxes (€)", min_value=0.0, step=100.0, key="net_monthly_salary"
)
partner_net_salary = st.number_input(
    "Partner net monthly salary — after taxes (€, optional)", min_value=0.0, step=100.0, key="partner_net_salary"
)

st.markdown("**Monthly expenses**")
housing_situation = st.selectbox(
    "Where do you currently live?",
    ["Renting", "Own it — paid off", "Own it — still paying a mortgage"],
    help="Just picks which field below is relevant — doesn't affect the calculation by itself.",
    key="housing_situation",
)

current_rent = 0.0
current_home_value = 0.0
current_home_remaining_loan = 0.0
current_home_loan_payment = 0.0

_LOAN_LABEL = "Existing loan/credit payments — car, consumer/personal/student loans, alimony (€/month)"

if housing_situation == "Renting":
    current_rent = st.number_input(
        "Current rent — reduces what you can afford until you buy (€/month)",
        min_value=0.0, step=50.0, key="current_rent",
    )
    existing_loan_payments = st.number_input(_LOAN_LABEL, min_value=0.0, step=50.0, key="existing_loan_payments")
elif housing_situation == "Own it — still paying a mortgage":
    st.markdown("Current home — same idea as an investment property below (Nachbeleihung unlocks equity):")
    home_col1, home_col2 = st.columns(2)
    with home_col1:
        current_home_value = st.number_input(
            "Current home's market value (€)", min_value=0.0, step=5000.0, key="current_home_value"
        )
        current_home_remaining_loan = st.number_input(
            "Remaining mortgage balance (€)", min_value=0.0, step=5000.0, key="current_home_remaining_loan"
        )
    with home_col2:
        current_home_loan_payment = st.number_input(
            "Monthly mortgage payment (€/month)", min_value=0.0, step=50.0, key="current_home_loan_payment"
        )
    existing_loan_payments = st.number_input(
        "Other existing loan/credit payments — car, consumer/personal/student loans, alimony, not the mortgage above (€/month)",
        min_value=0.0, step=50.0, key="existing_loan_payments",
    )
else:
    existing_loan_payments = st.number_input(_LOAN_LABEL, min_value=0.0, step=50.0, key="existing_loan_payments")

st.markdown("**Savings**")
available_savings = st.number_input(
    "Available savings (€)", min_value=0.0, step=1000.0, key="available_savings"
)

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
        st.caption(
            "Optional, only needed for Step 5's combined portfolio tax view (real AfA + real "
            "mortgage-interest split for this property, not an approximation):"
        )
        prop_col3, prop_col4 = st.columns(2)
        with prop_col3:
            st.number_input(
                "Year built (0 = skip — no AfA for this property in the combined view)",
                min_value=0, max_value=2100, step=1, key=f"prop_year_built_{pid}",
            )
        with prop_col4:
            st.number_input(
                "Its interest rate (%, 0 = skip — loan payment treated as pure interest instead)",
                min_value=0.0, max_value=15.0, step=0.1, format="%.2f", key=f"prop_interest_rate_{pid}",
            )
        prop_col5, prop_col6 = st.columns(2)
        with prop_col5:
            st.number_input(
                "Its Hausgeld (€/month, full amount, 0 = skip)",
                min_value=0.0, step=10.0, key=f"prop_hausgeld_{pid}",
            )
        with prop_col6:
            st.number_input(
                "Its building insurance (€/year, 0 = skip)",
                min_value=0.0, step=50.0, key=f"prop_insurance_{pid}",
            )
        if st.button("Remove this property", key=f"remove_prop_{pid}"):
            st.session_state.other_property_ids.remove(pid)
            st.rerun()

if st.button("+ Add another property"):
    new_id = st.session_state.next_property_id
    st.session_state.other_property_ids.append(new_id)
    st.session_state.next_property_id += 1
    st.rerun()

st.divider()

# ── Mortgage parameters — right before Calculate, the last decision before
# running the numbers, not sandwiched earlier between Savings and Other
# properties. ─────────────────────────────────────────────────────────────

st.markdown("**Mortgage parameters**")
fixed_rate_term_years = st.select_slider(
    "Fixed rate term (years)", options=[10, 15, 20, 25, 30], value=10,
    help="Shorter terms get the lowest rate (see Bank Comparison) and the biggest loan today — but leave more outstanding to refinance later.",
    key="fixed_rate_term_years",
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
    key="tilgung_rate_pct",
) / 100

# Persist current form state to disk every rerun — so a server restart
# doesn't wipe an in-progress form (see utils/persistence.py).
_to_persist = {k: st.session_state[k] for k in _STATIC_FORM_KEYS if k in st.session_state}
_to_persist["other_property_ids"] = st.session_state.other_property_ids
_to_persist["next_property_id"] = st.session_state.next_property_id
for _pid in st.session_state.other_property_ids:
    for _field in (
        "prop_value", "prop_remaining", "prop_payment", "prop_rent",
        "prop_year_built", "prop_interest_rate", "prop_hausgeld", "prop_insurance",
    ):
        _key = f"{_field}_{_pid}"
        if _key in st.session_state:
            _to_persist[_key] = st.session_state[_key]
save_form_state(_PAGE_KEY, _to_persist)

st.divider()
submitted = st.button("Calculate my buying power", type="primary")

# ── Result ──────────────────────────────────────────────────────────────────

if submitted:
    other_properties = []
    for pid in st.session_state.other_property_ids:
        raw_interest_rate_pct = st.session_state.get(f"prop_interest_rate_{pid}", 0.0)
        other_properties.append(
            OtherProperty(
                value=st.session_state.get(f"prop_value_{pid}", 0.0),
                remaining_loan=st.session_state.get(f"prop_remaining_{pid}", 0.0),
                loan_payment=st.session_state.get(f"prop_payment_{pid}", 0.0),
                rental_income=st.session_state.get(f"prop_rent_{pid}", 0.0),
                year_built=st.session_state.get(f"prop_year_built_{pid}", 0) or None,
                interest_rate=(raw_interest_rate_pct / 100) if raw_interest_rate_pct else None,
                hausgeld_monthly=st.session_state.get(f"prop_hausgeld_{pid}", 0.0) or None,
                insurance_annual=st.session_state.get(f"prop_insurance_{pid}", 0.0) or None,
            )
        )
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
        available_savings=available_savings,
        other_properties=other_properties,
        fixed_rate_term_years=fixed_rate_term_years,
        tilgung_rate=tilgung_rate,
    )

    result = calculate_buying_power(inputs)
    set_buying_power(result)

# Read back from session_state (not a local `result` variable) so the result
# section survives navigating away and back — the button's True value only
# lasts the one rerun it was clicked on, but the stored result doesn't.
stored_result = get_buying_power()
if stored_result is not None:
    st.divider()
    render_metric_row({"Bank likely limit (loan)": format_currency(stored_result.bank_likely_limit)})
    st.caption(
        f"Recommended search range: "
        f"{format_currency(stored_result.recommended_search_min)} – {format_currency(stored_result.recommended_search_max)}"
    )
    st.caption(f"Estimated monthly payment for that loan: {format_currency(stored_result.monthly_payment_for_max_loan)}")
    st.caption(
        f"Remaining balance after {stored_result.fixed_rate_term_years}y (what's left to refinance via "
        f"Anschlussfinanzierung): {format_currency(stored_result.remaining_balance_at_refinancing)}"
    )

    live_offset = get_live_market_offset()
    if live_offset is not None:
        st.caption(
            f"Mortgage rate calibrated against live Bank Comparison data: "
            f"{'+' if live_offset >= 0 else ''}{live_offset:.2%} vs. the static reference table."
        )
    else:
        st.caption("Mortgage rate: static reference table (no live Bank Comparison data available right now).")

    if submitted:
        # Only on a fresh calculation, not every revisit — avoids a repeat
        # LLM call (cost + latency) purely from navigating back to this page.
        try:
            render_explanation_block(explain_buying_power(stored_result))
        except Exception:
            st.caption("AI explanation unavailable right now — your numbers above are still accurate.")

    st.page_link("pages/2_Object_Check.py", label="Next → Object Check")
