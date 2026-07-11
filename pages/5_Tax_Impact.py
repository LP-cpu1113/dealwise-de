"""Phase 2 — Tax Module.

Multi-year Anlage V projection for the property analyzed in Deal Analysis,
using the real §32a EStG progressive tax formula to turn the deductible
loss/profit into an actual euro tax impact — Deal Analysis only ever
showed the deductible amount itself.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config.settings import STAFFELMIETE_TYPICAL_ANNUAL_GROWTH
from phase2.rate_forecast.mortgage_projection import project_mortgage_rate
from phase2.tax_module.income_tax import marginal_tax_rate
from phase2.tax_module.projection import project_anlage_v
from utils.formatting import format_currency
from utils.session_state import get_buying_power, get_deal_analysis, get_object_check

st.set_page_config(page_title="Tax Impact — DealWise", page_icon="🏠", layout="wide")
st.title("5 — Tax Impact")
st.caption("Multi-year Anlage V projection and real tax impact — Deutsche Einkommensteuer §32a EStG, 2026.")

object_check = get_object_check()
deal_analysis = get_deal_analysis()
buying_power = get_buying_power()

if not (object_check and deal_analysis and buying_power):
    st.info("Complete Buying Power → Object Check → Deal Analysis first to project taxes for a property.")
    st.stop()

st.warning(
    "**Applies only if this property will be rented out (Vermietung), not lived in yourself "
    "(Eigennutzung).** Every deduction below — AfA, mortgage interest, Hausgeld, insurance — is "
    "specific to Anlage V rental income. None of it applies to a self-occupied home: there's no "
    "rental income to deduct against, and AfA on an owner-occupied home isn't deductible under "
    "German tax law at all."
)

listing = object_check.listing

st.warning(
    "Simplified projection: rent grows a fixed rate every year, the interest "
    "rate can change once at refinancing, Hausgeld/insurance are held flat (no inflation), and your "
    "tax rate is fixed at today's income level for the whole projection."
)

with st.form("tax_module_form"):
    annual_gross_income = st.number_input(
        "Combined annual household income — before taxes (€/year)",
        min_value=0.0,
        step=1000.0,
        value=60000.0,
        help="Used only to look up the marginal tax rate (Grenzsteuersatz) — a stand-in for zvE. "
        "Gross, not net — before income tax, Soli, and social contributions.",
    )
    splitting = st.checkbox(
        "Married, filing jointly (Ehegattensplitting)",
        help="Applies the Splittingtarif — Grundtarif on half the combined income, doubled.",
    )
    years = st.slider("Projection horizon (years)", min_value=1, max_value=30, value=buying_power.fixed_rate_term_years)
    submitted = st.form_submit_button("Project Anlage V", type="primary")

_STATE_KEY = "_tax_module_last_inputs"
if submitted:
    st.session_state[_STATE_KEY] = {
        "annual_gross_income": annual_gross_income, "splitting": splitting, "years": years,
    }

# Read back the last-submitted inputs (not raw widget values above) so the
# projection survives navigating away and back — form_submit_button's True
# value only lasts the one rerun it was clicked on, but session_state doesn't.
_stored_inputs = st.session_state.get(_STATE_KEY)
if _stored_inputs is not None:
    annual_gross_income = _stored_inputs["annual_gross_income"]
    splitting = _stored_inputs["splitting"]
    years = _stored_inputs["years"]

    # Reuse Deal Analysis's own already-computed figures instead of
    # re-deriving them here — keeps this page's numbers consistent with
    # what Deal Analysis shows for the same listing (see hausgeld_net_monthly's
    # docstring in core/deal_analysis.py for why it's not the full Hausgeld).
    hausgeld_net_annual = deal_analysis.hausgeld_net_monthly * 12
    insurance_annual = deal_analysis.insurance_monthly * 12

    rent_growth_rates = [1 + STAFFELMIETE_TYPICAL_ANNUAL_GROWTH] * (years - 1)

    fixed_term = buying_power.fixed_rate_term_years
    refi_interest_rate = None
    if fixed_term < years:
        refi_interest_rate = project_mortgage_rate(fixed_term, deal_analysis.bankability_ltv_tier, fixed_term)

    rows = project_anlage_v(
        purchase_price=listing.purchase_price,
        year_built=listing.year_built,
        annual_rental_income=deal_analysis.monthly_rent * 12,
        loan_amount=deal_analysis.loan_amount,
        interest_rate=deal_analysis.interest_rate,
        tilgung_rate=buying_power.tilgung_rate,
        hausgeld_net_annual=hausgeld_net_annual,
        insurance_annual=insurance_annual,
        annual_gross_household_income=annual_gross_income,
        splitting=splitting,
        years=years,
        rent_growth_rates=rent_growth_rates,
        fixed_rate_term_years=fixed_term,
        refi_interest_rate=refi_interest_rate,
    )

    st.divider()

    if fixed_term < years:
        st.info(
            f"Your fixed-rate term (Sollzinsbindung) is **{fixed_term} years** — shorter than this "
            f"{years}-year projection. From year {fixed_term + 1} onward, the mortgage interest rate "
            f"changes to a projected **{refi_interest_rate:.2%}** (same real mean-reversion model as "
            "Interest Rate Forecast, at your deal's own LTV tier) — not the original rate held forever."
        )
    else:
        st.caption(f"Your fixed-rate term ({fixed_term} years) covers the whole {years}-year projection — no rate change assumed.")

    st.caption(
        f"Rental income grows {STAFFELMIETE_TYPICAL_ANNUAL_GROWTH:.0%}/year — a typical Staffelmiete "
        "assumption, not this listing's real contract. A real Staffelmiete must state exact euro "
        "amounts in the contract itself (§557a BGB)."
    )

    fig = go.Figure()
    fig.add_trace(go.Bar(x=[r.year for r in rows], y=[r.taxable_result for r in rows], name="Taxable result (€)"))
    fig.add_trace(
        go.Scatter(
            x=[r.year for r in rows], y=[r.tax_impact for r in rows], mode="lines+markers", name="Tax impact (€)"
        )
    )
    if fixed_term < years:
        fig.add_vline(x=fixed_term + 0.5, line_dash="dot", line_color="#8a8985")
        fig.add_annotation(x=fixed_term + 0.5, y=1, yref="paper", text="Anschlussfinanzierung", showarrow=False, yshift=10)

    _payoff_year = next((r.year for r in rows if r.mortgage_interest <= 0), None)
    if _payoff_year is not None and _payoff_year > 1:
        fig.add_vline(x=_payoff_year - 0.5, line_dash="dot", line_color="#3fa66e")
        fig.add_annotation(x=_payoff_year - 0.5, y=1, yref="paper", text="Loan fully repaid", showarrow=False, yshift=-10)

    fig.update_layout(
        yaxis_title="€ per year",
        xaxis_title="Year",
        height=400,
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    st.plotly_chart(fig, use_container_width=True)
    if _payoff_year is not None and _payoff_year > 1:
        st.caption(
            f"**Loan fully repaid in year {_payoff_year}** — no more interest to deduct, so taxable "
            "result usually jumps up from here. Only Hausgeld, insurance, and AfA remain."
        )
    elif years < 30:
        st.caption(
            f"Loan not yet fully repaid within this {years}-year horizon — extend the slider to see "
            "when it would be."
        )

    _table_df = pd.DataFrame(
        [
            {
                "Year": r.year,
                "Rental income (€/yr)": r.rental_income,
                "AfA depreciation (€/yr)": r.afa,
                "Mortgage interest (€/yr)": r.mortgage_interest,
                "Hausgeld — your net share (€/yr)": r.hausgeld,
                "Insurance (€/yr)": r.insurance,
                "Taxable result (€)": r.taxable_result,
                "Effect on your total tax bill (€)": r.tax_impact,
            }
            for r in rows
        ]
    ).set_index("Year")

    def _profit_color(value: float) -> str:
        """Taxable result: colored by benefit, not raw sign — negative means
        no tax owed (green, good), positive means you start paying tax on
        it (red)."""
        if value < 0:
            return "background-color: #dcece0; color: #2f5c3d"
        if value > 0:
            return "background-color: #f2dede; color: #6e3a3a"
        return ""

    _styled = (
        _table_df.style
        .format({col: format_currency for col in _table_df.columns})
        .map(_profit_color, subset=["Taxable result (€)", "Effect on your total tax bill (€)"])
    )
    st.table(_styled)
    with st.expander("What does each column mean?", expanded=True):
        st.markdown(
            "- **Rental income** — this listing's rent estimate × 12 (see above for whether it grows).\n"
            f"- **AfA** — formula: 80% of purchase price (the building; land doesn't count) × "
            f"{'2.5' if listing.year_built and listing.year_built < 1925 else '2'}% "
            f"({'before 1925' if listing.year_built and listing.year_built < 1925 else '1925 or newer'}) "
            f"= {format_currency(rows[0].afa)}/year for this listing. A renovation doesn't change the "
            "rate. **You never actually pay this** — no money leaves your account for it — it only "
            "exists on paper, to lower your tax bill.\n"
            "- **Mortgage interest** — the interest part of your loan payment. Shrinks every year "
            "(you're paying off more principal, less interest), until refinancing if your fixed term "
            "ends first.\n"
            "- **Hausgeld — your share** — the monthly building fee covers things like water, heating, "
            "the elevator, waste collection, and street cleaning — the tenant pays these back to you "
            "separately, so they're not really your money. Only ~20% stays with you: the building's "
            "own repair reserve and management fee.\n"
            "- **Insurance** — Germany has two separate insurances: the **building** "
            "(Wohngebäudeversicherung), which is yours as the owner and is what's shown here; and "
            "**contents/belongings** (Hausratversicherung), which is the tenant's own policy for their "
            "own things — never your cost, not included here at all. This app estimates the building "
            "insurance at €4/m² a year (a rule-of-thumb, not this specific building's real premium).\n"
            "- **Taxable result** — rent minus everything above. Green = a loss, no tax owed (good for "
            "you). Red = a profit, you start paying tax on it.\n"
            "- **Effect on your total tax bill** — Taxable result × your tax rate, in euros: how much "
            "this changes what you owe overall that year (combined with your other income)."
        )

    total_tax_impact = sum(r.tax_impact for r in rows)
    rate_used = marginal_tax_rate(annual_gross_income, splitting=splitting)
    st.caption(
        f"Marginal tax rate applied to the taxable result each year: **{rate_used:.1%}** "
        f"(held constant across the projection, at year 1's household income level)."
    )
    st.caption(
        f"Total tax impact over {years} years: {format_currency(total_tax_impact)} "
        f"({'saving' if total_tax_impact < 0 else 'additional tax'})."
    )
