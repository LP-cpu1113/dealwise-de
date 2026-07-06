"""Phase 2 — Tax Module.

Multi-year Anlage V projection for the property analyzed in Deal Analysis,
using the real §32a EStG progressive tax formula to turn the deductible
loss/profit into an actual euro tax impact — Deal Analysis only ever
showed the deductible amount itself.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from config.settings import ASSUMED_HAUSGELD_MONTHLY_PER_SQM, ASSUMED_INSURANCE_ANNUAL_PER_SQM, ASSUMED_MAINTENANCE_MONTHLY_PER_SQM
from phase2.rate_forecast.forecasting import fit_holt, forecast
from phase2.rate_forecast.mortgage_projection import project_mortgage_rate
from phase2.rent_history.historical import get_berlin_history
from phase2.tax_module.income_tax import marginal_tax_rate
from phase2.tax_module.projection import project_anlage_v
from utils.formatting import format_currency
from utils.persistence import load_form_state
from utils.session_state import get_buying_power, get_deal_analysis, get_object_check

st.set_page_config(page_title="Tax Module — DealWise", page_icon="🏠", layout="wide")
st.title("Tax Module")
st.caption("Multi-year Anlage V projection and real tax impact — Deutsche Einkommensteuer §32a EStG, 2026.")

object_check = get_object_check()
deal_analysis = get_deal_analysis()
buying_power = get_buying_power()

if not (object_check and deal_analysis and buying_power):
    st.info("Complete Buying Power → Object Check → Deal Analysis first to project taxes for a property.")
    st.stop()

st.warning(
    "**Applies only if this property will be rented out (Vermietung), not lived in yourself "
    "(Eigennutzung).** Every deduction below — AfA, mortgage interest, Hausgeld, insurance, "
    "maintenance — is specific to Anlage V rental income. None of it applies to a self-occupied "
    "home: there's no rental income to deduct against, and AfA on an owner-occupied home isn't "
    "deductible under German tax law at all."
)

listing = object_check.listing
is_berlin = (listing.bundesland or "").strip().lower() == "berlin"

st.warning(
    "Simplified projection, two parts of which are no longer flat: rental income can grow year over "
    "year (Berlin only — real Mietspiegel-based trend; elsewhere still flat, no equivalent sourced "
    "trend exists yet), and the mortgage interest rate can change once, at Anschlussfinanzierung, "
    "using the same real mean-reversion model as the Interest Rate Forecast page. Hausgeld, insurance "
    "and maintenance are still held flat (no cost inflation). The marginal tax rate is fixed at year "
    "1's level. Gross household income stands in for zvE (taxable income) — Werbungskostenpauschale, "
    "Sonderausgaben, and other deductions that would normally lower zvE aren't modeled. See "
    "phase2/tax_module/income_tax.py for the exact §32a EStG formula used."
)

_saved_buying_power_form = load_form_state("buying_power_form")
_default_gross = (
    (_saved_buying_power_form.get("gross_monthly_salary") or 0.0)
    + (_saved_buying_power_form.get("partner_gross_salary") or 0.0)
) * 12

with st.form("tax_module_form"):
    annual_gross_income = st.number_input(
        "Combined annual gross household income (€)",
        min_value=0.0,
        step=1000.0,
        value=_default_gross if _default_gross > 0 else 60000.0,
        help="Used only to look up the marginal tax rate (Grenzsteuersatz) — a stand-in for zvE. "
        "Pre-filled from your gross salary in Step 1 (Buying Power), if entered there — override if needed.",
    )
    if _default_gross > 0:
        st.caption(f"Pre-filled from Buying Power: {format_currency(_default_gross)}/year gross.")
    splitting = st.checkbox(
        "Married, filing jointly (Ehegattensplitting)",
        help="Applies the Splittingtarif — Grundtarif on half the combined income, doubled.",
    )
    years = st.slider("Projection horizon (years)", min_value=1, max_value=30, value=buying_power.fixed_rate_term_years)
    submitted = st.form_submit_button("Project Anlage V", type="primary")

if submitted:
    living_area = listing.living_area_sqm or 0.0
    listing_hausgeld = listing.hausgeld
    hausgeld_annual = (listing_hausgeld if listing_hausgeld is not None else living_area * ASSUMED_HAUSGELD_MONTHLY_PER_SQM) * 12
    insurance_annual = living_area * ASSUMED_INSURANCE_ANNUAL_PER_SQM
    maintenance_annual = living_area * ASSUMED_MAINTENANCE_MONTHLY_PER_SQM * 12

    rent_growth_rates = None
    if is_berlin:
        history = get_berlin_history()
        eur_per_sqm = [p.eur_per_sqm for p in sorted(history, key=lambda p: p.year)]
        fit = fit_holt(eur_per_sqm)
        fc = forecast(fit, years - 1) if years > 1 else []
        last_value = eur_per_sqm[-1]
        rent_growth_rates = []
        prev = last_value
        for v in fc:
            rent_growth_rates.append(v / prev if prev else 1.0)
            prev = v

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
        hausgeld_annual=hausgeld_annual,
        insurance_annual=insurance_annual,
        maintenance_annual=maintenance_annual,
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

    if is_berlin:
        st.caption("Rental income grows year over year using Berlin's real Mietspiegel trend (Holt's method) — not held flat.")
    else:
        st.caption(f"Rental income held flat — no sourced rent-growth trend exists yet for {listing.bundesland or 'this Bundesland'}.")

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
        f"Marginal tax rate applied to the taxable result each year: **{rate_used:.1%}** "
        f"(held constant across the projection, at year 1's household income level)."
    )
    st.caption(
        f"Total tax impact over {years} years: {format_currency(total_tax_impact)} "
        f"({'saving' if total_tax_impact < 0 else 'additional tax'})."
    )
