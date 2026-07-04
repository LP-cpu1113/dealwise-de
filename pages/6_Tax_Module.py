"""Phase 2 — Tax Module.

Multi-year Anlage V projection for the property analyzed in Step 3, using
the real §32a EStG progressive tax formula to turn the deductible
loss/profit into an actual euro tax impact — Step 3 only ever showed the
deductible amount itself.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from config.settings import ASSUMED_HAUSGELD_MONTHLY_PER_SQM, ASSUMED_INSURANCE_ANNUAL_PER_SQM, ASSUMED_MAINTENANCE_MONTHLY_PER_SQM
from phase2.tax_module.income_tax import marginal_tax_rate
from phase2.tax_module.projection import project_anlage_v
from utils.formatting import format_currency
from utils.session_state import get_buying_power, get_deal_analysis, get_object_check

st.set_page_config(page_title="Tax Module — DealWise", page_icon="🏠", layout="wide")
st.title("Tax Module")
st.caption("Multi-year Anlage V projection and real tax impact — Deutsche Einkommensteuer §32a EStG, 2026.")

object_check = get_object_check()
deal_analysis = get_deal_analysis()
buying_power = get_buying_power()

if not (object_check and deal_analysis and buying_power):
    st.info("Complete Steps 1-3 first (Buying Power → Object Check → Deal Analysis) to project taxes for a property.")
    st.stop()

st.warning(
    "Simplified projection: rent, Hausgeld, insurance, and maintenance are held flat across years "
    "(no growth/inflation). The marginal tax rate is fixed at year 1's level. Gross household income "
    "stands in for zvE (taxable income) — Werbungskostenpauschale, Sonderausgaben, and other "
    "deductions that would normally lower zvE aren't modeled. See phase2/tax_module/income_tax.py "
    "for the exact §32a EStG formula used."
)

with st.form("tax_module_form"):
    annual_gross_income = st.number_input(
        "Combined annual gross household income (€)",
        min_value=0.0,
        step=1000.0,
        value=60000.0,
        help="Used only to look up the marginal tax rate (Grenzsteuersatz) — a stand-in for zvE.",
    )
    splitting = st.checkbox(
        "Married, filing jointly (Ehegattensplitting)",
        help="Applies the Splittingtarif — Grundtarif on half the combined income, doubled.",
    )
    years = st.slider("Projection horizon (years)", min_value=1, max_value=20, value=10)
    submitted = st.form_submit_button("Project Anlage V", type="primary")

if submitted:
    living_area = object_check.listing.living_area_sqm or 0.0
    listing_hausgeld = object_check.listing.hausgeld
    hausgeld_annual = (listing_hausgeld if listing_hausgeld is not None else living_area * ASSUMED_HAUSGELD_MONTHLY_PER_SQM) * 12
    insurance_annual = living_area * ASSUMED_INSURANCE_ANNUAL_PER_SQM
    maintenance_annual = living_area * ASSUMED_MAINTENANCE_MONTHLY_PER_SQM * 12

    rows = project_anlage_v(
        purchase_price=object_check.listing.purchase_price,
        year_built=object_check.listing.year_built,
        annual_rental_income=deal_analysis.monthly_rent * 12,
        loan_amount=deal_analysis.loan_amount,
        interest_rate=deal_analysis.interest_rate,
        tilgung_rate=buying_power.tilgung_rate,
        hausgeld_annual=hausgeld_annual,
        insurance_annual=insurance_annual,
        maintenance_annual=maintenance_annual,
        annual_gross_household_income=annual_gross_income,
        splitting=splitting,
        years=years,
    )

    st.divider()

    fig = go.Figure()
    fig.add_trace(go.Bar(x=[r.year for r in rows], y=[r.taxable_result for r in rows], name="Taxable result (€)"))
    fig.add_trace(
        go.Scatter(
            x=[r.year for r in rows], y=[r.tax_impact for r in rows], mode="lines+markers", name="Tax impact (€)"
        )
    )
    fig.update_layout(
        yaxis_title="€ per year",
        xaxis_title="Year",
        height=400,
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    st.plotly_chart(fig, use_container_width=True)

    st.table(
        [
            {
                "Year": r.year,
                "Rent": format_currency(r.rental_income),
                "AfA": format_currency(r.afa),
                "Interest": format_currency(r.mortgage_interest),
                "Hausgeld": format_currency(r.hausgeld),
                "Taxable result": format_currency(r.taxable_result),
                "Tax impact": format_currency(r.tax_impact),
            }
            for r in rows
        ]
    )

    total_tax_impact = sum(r.tax_impact for r in rows)
    rate_used = marginal_tax_rate(annual_gross_income, splitting=splitting)
    st.caption(
        f"Total tax impact over {years} years: {format_currency(total_tax_impact)} "
        f"({'saving' if total_tax_impact < 0 else 'additional tax'}), at a "
        f"{rate_used:.1%} marginal rate held constant across the projection."
    )
