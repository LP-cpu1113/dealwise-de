"""Deal Suggestions — real, currently-listed properties (immobilien.de,
not Kleinanzeigen — see scraping/sale_listings.py) within your Step 1
budget, run through the SAME check_object()/analyze_deal() pipeline as
Step 2/3, ranked by real Investment Score — not just a shallow yield number.

Live, on-demand only: nothing here is stored between runs, since a
for-sale listing can be gone within days. Every click re-fetches what's
actually on the market right now.
"""

from __future__ import annotations

import streamlit as st

from core.deal_analysis import analyze_deal
from core.object_check import check_object
from scraping.sale_listings import find_similar_deals
from utils.formatting import format_currency
from utils.session_state import get_buying_power

st.set_page_config(page_title="Deal Suggestions — DealWise", page_icon="🏠", layout="wide")
st.title("Deal Suggestions")
st.caption(
    "Real, currently-listed properties on immobilien.de within your budget — each run through the "
    "same full analysis as Step 2/3 (Investment Score, cash flow, tax), fetched live right now, not "
    "from a stored dataset."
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
        analyzed = []
        for s in suggestions:
            try:
                object_check = check_object(s.listing, buying_power)
                deal_analysis = analyze_deal(
                    s.listing, object_check, buying_power, monthly_rent=s.predicted_rent_monthly
                )
                analyzed.append((s, deal_analysis))
            except ValueError:
                analyzed.append((s, None))

        analyzed.sort(key=lambda pair: -(pair[1].investment_score.total_score if pair[1] else -1))

        for s, deal_analysis in analyzed:
            c = s.candidate
            with st.container(border=True):
                st.subheader(c.title)
                cols = st.columns(4)
                cols[0].metric("Price", format_currency(c.price))
                cols[1].metric("Area", f"{c.area_sqm:.0f} m²")
                cols[2].metric("Predicted rent", f"{format_currency(s.predicted_rent_monthly)}/mo")
                cols[3].metric("Gross yield", f"{s.gross_yield:.1%}")

                if deal_analysis is not None:
                    cols2 = st.columns(4)
                    cols2[0].metric("Investment Score", f"{deal_analysis.investment_score.total_score:.0f}/100")
                    cols2[1].metric("Monthly cash flow", format_currency(deal_analysis.monthly_cash_flow))
                    cols2[2].metric("Year-1 tax estimate", format_currency(deal_analysis.tax_estimate_year1))
                    cols2[3].metric("Refinancing risk", deal_analysis.refinancing_risk.capitalize())
                else:
                    st.caption("Full analysis unavailable for this listing (missing purchase price).")

                st.link_button("View listing on immobilien.de", "https://www.immobilien.de" + c.href)

st.caption(
    "Sorted by Investment Score (same 0-100 scale as Step 3) — gross yield alone doesn't account for "
    "financing costs, tax, or purchase-side fees. See Step 3 — Deal Analysis for the full breakdown "
    "on whichever listing you pick."
)
