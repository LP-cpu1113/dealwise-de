"""Deal Suggestions — real, currently-listed properties (immobilien.de,
not Kleinanzeigen — see scraping/sale_listings.py) within your Step 1
budget, ranked by predicted rental yield.

Live, on-demand only: nothing here is stored between runs, since a
for-sale listing can be gone within days. Every click re-fetches what's
actually on the market right now.
"""

from __future__ import annotations

import streamlit as st

from scraping.sale_listings import find_similar_deals
from utils.formatting import format_currency
from utils.session_state import get_buying_power

st.set_page_config(page_title="Deal Suggestions — DealWise", page_icon="🏠", layout="wide")
st.title("Deal Suggestions")
st.caption(
    "Real, currently-listed properties on immobilien.de within your budget, ranked by predicted "
    "rental yield — fetched live, right now, not from a stored dataset."
)

buying_power = get_buying_power()
if buying_power is None:
    st.warning("Complete Step 1 — Buying Power first.")
    st.page_link("pages/1_Buying_Power.py", label="← Go to Buying Power")
    st.stop()

st.metric("Your budget (max safe purchase price)", format_currency(buying_power.max_safe_price))
city_slug = st.selectbox("City", options=["berlin"], help="Only Berlin is covered so far.")

if st.button("Find real listings within budget", type="primary"):
    with st.spinner("Searching immobilien.de for what's actually on the market right now..."):
        suggestions = find_similar_deals(budget=buying_power.max_safe_price, city_slug=city_slug, max_results=5)

    if not suggestions:
        st.info("No listings currently within budget were found in this live search. Try again later — inventory changes daily.")
    else:
        for s in suggestions:
            c = s.candidate
            with st.container(border=True):
                st.subheader(c.title)
                cols = st.columns(4)
                cols[0].metric("Price", format_currency(c.price))
                cols[1].metric("Area", f"{c.area_sqm:.0f} m²")
                cols[2].metric("Predicted rent", f"{format_currency(s.predicted_rent_monthly)}/mo")
                cols[3].metric("Gross yield", f"{s.gross_yield:.1%}")
                st.link_button("View listing on immobilien.de", "https://www.immobilien.de" + c.href)

st.caption(
    "Gross yield = predicted annual rent ÷ purchase price — a screening signal, not a full return "
    "calculation (see Deal Analysis for financing costs, tax, and cash flow on a specific listing)."
)
