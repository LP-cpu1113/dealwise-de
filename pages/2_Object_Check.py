"""Step 2 — Object Check.

User pastes a listing URL. Kleinanzeigen.de listings are scraped
automatically via Playwright. Immowelt/ImmoScout24 URLs (and anything else
that isn't Kleinanzeigen, or any scrape failure) fall back to a manual input
form — never a blank screen. Then compare against Step 1's buying power.
"""

from __future__ import annotations

import streamlit as st

from config.settings import GRUNDERWERBSTEUER_RATES
from core.models import ListingData
from core.object_check import check_object
from llm.explainer import explain_object_check
from scraping import ScrapingFailed, get_listing
from ui.components import render_explanation_block, render_metric_row, render_verdict_badge
from utils.formatting import format_currency
from utils.session_state import get_buying_power, set_object_check

BUNDESLAND_OPTIONS = ["Unknown (use national average)"] + sorted(
    k for k in GRUNDERWERBSTEUER_RATES if k != "default"
)

st.set_page_config(page_title="Object Check — DealWise", page_icon="🏠", layout="wide")
st.title("Step 2 — Object Check")
st.caption(
    "Paste a Kleinanzeigen.de listing URL for automatic analysis. "
    "Other sites (Immowelt, ImmoScout24) aren't auto-scraped yet — "
    "you'll get a quick manual entry form instead."
)

buying_power = get_buying_power()
if buying_power is None:
    st.warning("Complete Step 1 — Buying Power first.")
    st.page_link("pages/1_Buying_Power.py", label="← Go to Buying Power")
    st.stop()

# ── URL input + scrape ────────────────────────────────────────────────────────

url = st.text_input("Listing URL (Kleinanzeigen.de, Immowelt, or ImmoScout24)")
bundesland_choice = st.selectbox(
    "Bundesland (for accurate Grunderwerbsteuer — scraped listings only give city/postal code)",
    BUNDESLAND_OPTIONS,
)
scrape_clicked = st.button("Analyze listing", type="primary")

listing: ListingData | None = None

if scrape_clicked and url:
    with st.spinner("Scraping listing..."):
        try:
            listing = get_listing(url)
        except ScrapingFailed as e:
            st.warning(f"{e} Please enter the listing details manually below.")

# ── Manual fallback form (always available, never a dead end) ────────────────

with st.expander("Enter listing details manually", expanded=listing is None and scrape_clicked):
    with st.form("manual_listing_form"):
        purchase_price = st.number_input("Purchase price (€)", min_value=0.0, step=1000.0)
        living_area_sqm = st.number_input("Living area (m²)", min_value=0.0, step=1.0)
        rooms = st.number_input("Number of rooms", min_value=0.0, step=0.5)
        year_built = st.number_input("Year built", min_value=1800, max_value=2100, step=1)
        energy_class = st.selectbox("Energy class", ["A+", "A", "B", "C", "D", "E", "F", "G", "H", "Unknown"])
        location = st.text_input("Location / district")
        listed_rent = st.number_input("Listed rent (€/month, if known)", min_value=0.0, step=50.0)
        hausgeld = st.number_input("Hausgeld (€/month, if known)", min_value=0.0, step=10.0)

        manual_submitted = st.form_submit_button("Use manual data")

        if manual_submitted:
            listing = ListingData(
                source_url=url or "manual-entry",
                source_site="manual",
                purchase_price=purchase_price,
                living_area_sqm=living_area_sqm,
                rooms=rooms,
                year_built=year_built,
                energy_class=energy_class,
                location=location,
                listed_rent=listed_rent or None,
                hausgeld=hausgeld or None,
                was_manually_entered=True,
            )

# ── Result ──────────────────────────────────────────────────────────────────

if listing is not None:
    if bundesland_choice != "Unknown (use national average)":
        listing = listing.model_copy(update={"bundesland": bundesland_choice})

    try:
        result = check_object(listing, buying_power)
        set_object_check(result)

        st.divider()
        render_verdict_badge(result.verdict)
        render_metric_row(
            {
                "Grunderwerbsteuer": format_currency(result.purchase_costs.grunderwerbsteuer),
                "Notary": format_currency(result.purchase_costs.notary_costs),
                "Makler": format_currency(result.purchase_costs.makler_costs),
                "Total purchase costs": format_currency(result.purchase_costs.total_purchase_costs),
            }
        )

        try:
            render_explanation_block(explain_object_check(result))
        except Exception:
            st.caption("AI explanation unavailable right now — the numbers above are still accurate.")

        st.page_link("pages/3_Deal_Analysis.py", label="Next → Deal Analysis")

    except ValueError as e:
        st.warning(str(e))
