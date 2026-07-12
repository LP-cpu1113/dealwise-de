"""Deal Suggestions — real, currently-listed properties (immobilien.de and
Quoka.de, not Kleinanzeigen — see scraping/sale_listings.py) within your
Step 1 budget, run through the SAME check_object()/analyze_deal() pipeline
as Step 2/3, ranked by real Investment Score — not just a shallow yield
number.

Live, on-demand only: nothing here is stored between runs, since a
for-sale listing can be gone within days. Every click re-fetches what's
actually on the market right now.
"""

from __future__ import annotations

import streamlit as st

from config.settings import PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS
from core.deal_analysis import analyze_deal
from core.object_check import check_object
from phase2.rent_model.clip_photo_score import score_listing_modernness
from scraping.sale_listings import fetch_photo_urls, find_similar_deals
from utils.formatting import format_currency
from utils.session_state import get_buying_power, set_object_check

st.title("7 — Deal Suggestions")
st.caption(
    "Real, currently-listed properties on immobilien.de and Quoka.de within your budget — each run "
    "through the same full analysis as Step 2/3 (Investment Score, cash flow, tax), fetched live "
    "right now, not from a stored dataset. Tenant-occupied (\"vermietet\") listings are excluded "
    "entirely — the predicted rent/yield here assumes a market-rate new tenancy, which doesn't apply "
    "once you'd be inheriting someone else's existing lease (§566 BGB)."
)

buying_power = get_buying_power()
if buying_power is None:
    st.warning("Complete Step 1 — Buying Power first.")
    st.page_link("pages/1_Buying_Power.py", label="← Go to Buying Power")
    st.stop()

st.metric("Your budget (max safe purchase price)", format_currency(buying_power.max_safe_price))
city_slug = st.selectbox("City", options=["berlin"], help="Only Berlin is covered so far.")
sort_choice = st.radio(
    "Rank results by",
    ["Best yield", "Closest to my budget"],
    help="Best yield ranks by predicted rent/price — real gap found manually 2026-07-12: this "
    "structurally favors small/cheap units (they carry a real per-sqm rent premium), so a "
    "high-budget search can end up showing only cheap listings. Closest to my budget instead "
    "ranks by price descending, for deploying the full amount rather than optimizing yield alone.",
)
sort_by = "price" if sort_choice == "Closest to my budget" else "yield"

if st.button("Find real listings within budget", type="primary"):
    with st.spinner("Searching immobilien.de and Quoka.de for what's actually on the market right now..."):
        suggestions = find_similar_deals(
            budget=buying_power.max_safe_price, city_slug=city_slug, max_results=5, sort_by=sort_by
        )
    st.session_state["_deal_suggestions_results"] = suggestions

suggestions = st.session_state.get("_deal_suggestions_results")

if suggestions is not None:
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
                analyzed.append((s, object_check, deal_analysis))
            except ValueError:
                analyzed.append((s, None, None))

        analyzed.sort(key=lambda t: -(t[2].investment_score.total_score if t[2] else -1))

        for s, object_check, deal_analysis in analyzed:
            c = s.candidate
            with st.container(border=True):
                st.subheader(c.title)
                if c.is_provisionsfrei:
                    st.warning(
                        "**Makler fee assumed to be €0** — based on this listing's own "
                        "\"provisionsfrei\"/\"keine Provision\" claim, not a confirmed fact. Purchase "
                        "costs and Investment Score above could be understated if that turns out to "
                        "be inaccurate."
                    )
                cols = st.columns(4)
                cols[0].metric("Price", format_currency(c.price))
                cols[1].metric("Area", f"{c.area_sqm:.0f} m²")
                cols[2].metric("Predicted rent", f"{format_currency(s.predicted_rent_monthly)}/mo")
                cols[3].metric("Gross yield", f"{s.gross_yield:.1%}")
                _room_bucket = min(round(c.rooms or 1), 4) if c.rooms else 1
                _range = PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS.get(city_slug, {}).get(_room_bucket)
                if _range:
                    st.caption(
                        f"Predicted rent is kept within a rough {_room_bucket}-room {city_slug.title()} "
                        f"sanity range ({format_currency(_range[0])}–{format_currency(_range[1])}) — a "
                        "practitioner judgment call, not a measured statistic, applied as a last-resort "
                        "backstop on top of the model's own calibration."
                    )
                if c.area_sqm <= 45:
                    st.caption(
                        "This prediction assumes a standard *unfurnished* lease — the rent model "
                        "excludes furnished listings entirely. For a small unit like this, furnishing "
                        "it and targeting students/expats/short-stay tenants is a real alternative "
                        "strategy: live comps found this session (Berlin, similar size, Baujahr 2016) "
                        "asked 22–30 €/m² furnished, vs. ~17 €/m² unfurnished — a small, opportunistic "
                        "sample (3 listings, one operator), not a validated estimate."
                    )

                if deal_analysis is not None:
                    cols2 = st.columns(4)
                    cols2[0].metric("Investment Score", f"{deal_analysis.investment_score.total_score:.0f}/100")
                    cols2[1].metric("Monthly cash flow", format_currency(deal_analysis.monthly_cash_flow))
                    cols2[2].metric("Year-1 tax estimate", format_currency(deal_analysis.tax_estimate_year1))
                    cols2[3].metric("Refinancing risk", deal_analysis.refinancing_risk.capitalize())
                else:
                    st.caption("Full analysis unavailable for this listing (missing purchase price).")

                link_col, load_col, photo_col = st.columns(3)
                with link_col:
                    st.link_button(f"View listing on {c.source}", c.href)
                with load_col:
                    if object_check is not None and st.button("Load into Deal Analysis", key=f"load_{c.href}"):
                        set_object_check(object_check)
                        st.switch_page("pages/3_Deal_Analysis.py")
                with photo_col:
                    if st.button("Score photos (CLIP)", key=f"clip_{c.href}"):
                        with st.spinner("Scoring photo condition — first run downloads the CLIP model..."):
                            photo_urls = fetch_photo_urls(c)
                            score = score_listing_modernness(photo_urls) if photo_urls else None
                        st.session_state[f"_clip_score_{c.href}"] = score

                clip_score = st.session_state.get(f"_clip_score_{c.href}")
                if clip_score is not None:
                    st.caption(
                        f"📷 Photo condition score: **{clip_score:.0%} modern** (CLIP, averaged across all "
                        "photos — a supplementary signal, not part of the yield/score above. Validated on "
                        "only 15 listings so far, see phase2/rent_model/clip_photo_score.py — informational, not authoritative)."
                    )
                elif f"_clip_score_{c.href}" in st.session_state:
                    st.caption("Photo condition score unavailable — no scoreable photos found on this listing.")

st.caption(
    "Sorted by Investment Score (same 0-100 scale as Step 3) — gross yield alone doesn't account for "
    "financing costs, tax, or purchase-side fees. See Step 3 — Deal Analysis for the full breakdown "
    "on whichever listing you pick."
)
