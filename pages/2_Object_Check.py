"""Step 2 — Object Check.

User pastes a listing URL. Kleinanzeigen.de, immobilien.de, and Quoka.de
listings are scraped automatically via Playwright (see
config.settings.SUPPORTED_SOURCES). Immowelt/ImmoScout24/Kalaydo URLs (AGB-
blocked, config.settings.MANUAL_ONLY_SOURCES) and anything else unrecognized,
or any scrape failure, fall back to a manual input form — never a blank
screen. Then compare against Step 1's buying power.
"""

from __future__ import annotations

import streamlit as st

from config.settings import (
    ASSUMED_HAUSGELD_MONTHLY_PER_SQM,
    GRUNDERWERBSTEUER_RATES,
    HAUSGELD_HIGH_WARNING_MULTIPLIER,
    MAKLER_RATE,
    POOR_ENERGY_CLASSES,
)
from core.models import ListingData
from core.object_check import check_object
from core.plz_bundesland import bundesland_from_plz
from llm.explainer import explain_object_check
from scraping import ScrapingFailed, get_listing
from scraping.rent_comps import era_from_year, extract_plz
from ui.components import render_explanation_block, render_metric_row, render_verdict_badge
from utils.formatting import format_currency
from utils.persistence import load_form_state, save_form_state
from utils.session_state import get_buying_power, get_object_check, set_object_check

BUNDESLAND_OPTIONS = ["Unknown (use national average)"] + sorted(
    k for k in GRUNDERWERBSTEUER_RATES if k != "default"
)

_PAGE_KEY = "object_check_form"
_FORM_KEYS = [
    "listing_url", "manual_purchase_price", "manual_living_area_sqm", "manual_rooms",
    "manual_year_built", "manual_last_renovated_year", "manual_energy_class", "manual_location",
    "manual_listed_rent", "manual_hausgeld", "manual_kitchen_choice", "manual_balcony_choice",
    "manual_elevator_choice", "bundesland_override",
]

for _k, _v in load_form_state(_PAGE_KEY).items():
    st.session_state.setdefault(_k, _v)

st.title("2 — Object Check")
st.caption(
    "Paste a Kleinanzeigen.de, immobilien.de, or Quoka.de listing URL for automatic analysis. "
    "Other sites (Immowelt, ImmoScout24) aren't auto-scraped — "
    "you'll get a quick manual entry form instead."
)

buying_power = get_buying_power()
if buying_power is None:
    st.warning("Complete Step 1 — Buying Power first.")
    st.page_link("pages/1_Buying_Power.py", label="← Go to Buying Power")
    st.stop()

# ── URL input + scrape ────────────────────────────────────────────────────────

url = st.text_input("Listing URL", key="listing_url")
scrape_clicked = st.button("Analyze listing", type="primary")

listing: ListingData | None = None

if scrape_clicked and url:
    with st.spinner("Scraping listing..."):
        try:
            listing = get_listing(url)
        except ScrapingFailed as e:
            st.warning(f"{e} Please enter the listing details manually below.")

# ── Manual entry form (always available, expanded by default — not just a
# fallback for a failed scrape. Real user request 2026-07-12: checking a
# listing from a site this app can't auto-scrape, e.g. ImmoScout24/
# Immowelt, needs this discoverable up front, not hidden behind a click
# someone might not know to make.) ────────────────────────────────────────

with st.expander("Enter listing details manually", expanded=True):
    with st.form("manual_listing_form"):
        purchase_price = st.number_input("Purchase price (€)", min_value=0.0, step=1000.0, key="manual_purchase_price")
        living_area_sqm = st.number_input("Living area (m²)", min_value=0.0, step=1.0, key="manual_living_area_sqm")
        rooms = st.number_input("Number of rooms", min_value=0.0, step=0.5, key="manual_rooms")
        year_built = st.number_input("Year built", min_value=1800, max_value=2100, step=1, key="manual_year_built")
        last_renovated_year = st.number_input(
            "Last renovated year (0 = unknown/never)", min_value=0, max_value=2100, step=1, key="manual_last_renovated_year"
        )
        energy_class = st.selectbox(
            "Energy class", ["A+", "A", "B", "C", "D", "E", "F", "G", "H", "Unknown"], key="manual_energy_class"
        )
        location = st.text_input("Location / district", key="manual_location")
        listed_rent = st.number_input("Listed rent (€/month, if known)", min_value=0.0, step=50.0, key="manual_listed_rent")
        hausgeld = st.number_input("Hausgeld (€/month, if known)", min_value=0.0, step=10.0, key="manual_hausgeld")

        amenity_col1, amenity_col2, amenity_col3 = st.columns(3)
        _TRI_STATE = ["Unknown", "Yes", "No"]
        with amenity_col1:
            kitchen_choice = st.selectbox("Fitted kitchen (Einbauküche)?", _TRI_STATE, key="manual_kitchen_choice")
        with amenity_col2:
            balcony_choice = st.selectbox("Balcony/terrace?", _TRI_STATE, key="manual_balcony_choice")
        with amenity_col3:
            elevator_choice = st.selectbox("Elevator?", _TRI_STATE, key="manual_elevator_choice")

        manual_submitted = st.form_submit_button("Use manual data")

        if manual_submitted:
            _tri_state_to_bool = {"Unknown": None, "Yes": True, "No": False}
            listing = ListingData(
                source_url=url or "manual-entry",
                source_site="manual",
                purchase_price=purchase_price,
                living_area_sqm=living_area_sqm,
                rooms=rooms,
                year_built=year_built,
                last_renovated_year=last_renovated_year or None,
                energy_class=energy_class,
                location=location,
                listed_rent=listed_rent or None,
                hausgeld=hausgeld or None,
                has_fitted_kitchen=_tri_state_to_bool[kitchen_choice],
                has_balcony=_tri_state_to_bool[balcony_choice],
                has_elevator=_tri_state_to_bool[elevator_choice],
                was_manually_entered=True,
            )

# Nothing scraped/submitted this run (e.g. navigated away and back) — fall
# back to the last stored result instead of leaving the page blank until the
# user clicks the button again. A fresh scrape/manual submit above always
# overrides this.
is_fresh_submission = scrape_clicked or manual_submitted
if listing is None:
    _previous = get_object_check()
    if _previous is not None:
        listing = _previous.listing

# ── Result ──────────────────────────────────────────────────────────────────

if listing is not None:
    detected_plz = extract_plz(listing.location)
    detected_bundesland = bundesland_from_plz(detected_plz) if detected_plz else None
    if detected_bundesland:
        listing = listing.model_copy(update={"bundesland": detected_bundesland})
        st.caption(f"Bundesland detected from postal code {detected_plz}: **{detected_bundesland}**")
    else:
        st.caption("Couldn't detect Bundesland from the listing's location — pick it manually for accurate Grunderwerbsteuer.")

    bundesland_override = st.selectbox(
        "Bundesland (override if the detection above is wrong or missing)",
        BUNDESLAND_OPTIONS,
        index=(BUNDESLAND_OPTIONS.index(detected_bundesland) if detected_bundesland in BUNDESLAND_OPTIONS else 0),
        key="bundesland_override",
    )
    if bundesland_override != "Unknown (use national average)":
        listing = listing.model_copy(update={"bundesland": bundesland_override})

    try:
        result = check_object(listing, buying_power)
        set_object_check(result)

        st.divider()
        render_verdict_badge(result.verdict)

        era = era_from_year(listing.year_built)
        era_label = {"altbau": "Altbau", "neubau": "Neubau"}.get(era, "Unknown (mid-century)" if listing.year_built else "Unknown")

        st.subheader("Listing")
        render_metric_row(
            {
                "Purchase price": format_currency(listing.purchase_price or 0),
                "Living area": f"{listing.living_area_sqm:.0f} m²" if listing.living_area_sqm else "Unknown",
                "Rooms": f"{listing.rooms:.1f}" if listing.rooms else "Unknown",
                "Year built": f"{listing.year_built} ({era_label})" if listing.year_built else "Unknown",
            }
        )
        render_metric_row(
            {
                "Hausgeld": format_currency(listing.hausgeld) + "/month" if listing.hausgeld else "Unknown",
                "Energy class": listing.energy_class or "Unknown",
                "Bundesland": listing.bundesland or "Unknown",
                "Last renovated": str(listing.last_renovated_year) if listing.last_renovated_year else "Unknown",
            }
        )

        def _tri_state_label(value: bool | None) -> str:
            return {True: "Yes", False: "No", None: "Unknown"}[value]

        render_metric_row(
            {
                "Fitted kitchen": _tri_state_label(listing.has_fitted_kitchen),
                "Balcony/terrace": _tri_state_label(listing.has_balcony),
                "Elevator": _tri_state_label(listing.has_elevator),
            },
            num_columns=4,
        )
        st.caption(
            f"Location: {listing.location or 'Unknown'} · Source: {listing.source_site}"
            + (" (manually entered)" if listing.was_manually_entered else "")
        )

        if listing.hausgeld and listing.living_area_sqm:
            hausgeld_per_sqm = listing.hausgeld / listing.living_area_sqm
            if hausgeld_per_sqm > ASSUMED_HAUSGELD_MONTHLY_PER_SQM * HAUSGELD_HIGH_WARNING_MULTIPLIER:
                energy_note = (
                    f" This may be linked to the {listing.energy_class} energy class — an older, "
                    "inefficient building's WEG often sets aside a larger Instandhaltungsrücklage "
                    "(maintenance reserve) in anticipation of a costly heating system replacement."
                    if listing.energy_class in POOR_ENERGY_CLASSES
                    else " Ask the seller/Hausverwaltung for a Hausgeld breakdown before buying."
                )
                st.warning(
                    f"Hausgeld is {format_currency(hausgeld_per_sqm)}/m² — "
                    f"{hausgeld_per_sqm / ASSUMED_HAUSGELD_MONTHLY_PER_SQM:.1f}x the "
                    f"{format_currency(ASSUMED_HAUSGELD_MONTHLY_PER_SQM)}/m² typically assumed."
                    + energy_note
                )

        st.subheader("Purchase costs")
        with st.container(border=True):
            st.metric("Total purchase costs", format_currency(result.purchase_costs.total_purchase_costs))
        st.caption(
            f"Made up of: Grunderwerbsteuer {format_currency(result.purchase_costs.grunderwerbsteuer)} · "
            f"Notary {format_currency(result.purchase_costs.notary_costs)} · "
            f"Grundbuch {format_currency(result.purchase_costs.grundbuch_costs)} · "
            f"Makler {format_currency(result.purchase_costs.makler_costs)}"
        )
        if listing.is_provisionsfrei:
            st.warning(
                "**Makler fee assumed to be €0** because this listing's own text says "
                "\"provisionsfrei\"/\"keine Provision\" — that's the seller/agent's own unverified "
                "claim, not a confirmed fact. If it turns out not to be accurate, add back "
                f"~{format_currency(listing.purchase_price * MAKLER_RATE if listing.purchase_price else 0)} "
                "(the standard Makler rate) to your real budget."
            )
        st.warning(
            "Even with 100% bank financing of the purchase price (Vollfinanzierung), this amount is "
            "**not** covered by the loan — German banks lend against the property, not these fees. "
            "You need this in cash/equity on top of whatever the bank finances."
        )

        if is_fresh_submission:
            # Only on a fresh scrape/manual submit, not every revisit —
            # avoids a repeat LLM call (cost + latency) purely from
            # navigating back to this page.
            try:
                render_explanation_block(explain_object_check(result))
            except Exception:
                st.caption("AI explanation unavailable right now — the numbers above are still accurate.")

        st.page_link("pages/3_Deal_Analysis.py", label="Next → Deal Analysis")

    except ValueError as e:
        st.warning(str(e))

# Persist current form state to disk every rerun — so a server restart
# doesn't wipe an in-progress form (see utils/persistence.py).
save_form_state(_PAGE_KEY, {k: st.session_state[k] for k in _FORM_KEYS if k in st.session_state})
