"""DealWise — AI-powered German real estate investment analyzer.

Entry point. Streamlit renders pages/ automatically; this file shows the
landing/home screen and sets global page config.
"""

import streamlit as st

st.set_page_config(
    page_title="DealWise",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Header ────────────────────────────────────────────────────────────────────

st.title("DealWise")
st.subheader("AI-powered German real estate investment analyzer")

st.markdown(
    """
    **One question, answered from every angle.**

    > *Should I buy this investment property?*

    ---
    """
)

# ── Core flow (1-3) ──────────────────────────────────────────────────────────

st.markdown("### Answer the core question")

col1, col2, col3 = st.columns(3)

with col1:
    st.info(
        "**1 — Buying Power**\n\n"
        "Find out how much bank financing you can realistically get "
        "based on your income and existing obligations."
    )
    st.page_link("pages/1_Buying_Power.py", label="Start → Buying Power")

with col2:
    st.info(
        "**2 — Object Check**\n\n"
        "Paste a Kleinanzeigen, immobilien.de, or Quoka.de listing URL — "
        "scraped automatically and compared against your buying power. "
        "Other sites (ImmoScout24, Immowelt) can be entered manually."
    )
    st.page_link("pages/2_Object_Check.py", label="Start → Object Check")

with col3:
    st.info(
        "**3 — Deal Analysis**\n\n"
        "Full investment score, monthly cash flow, 10-year equity "
        "projection, and plain-language AI summary."
    )
    st.page_link("pages/3_Deal_Analysis.py", label="Start → Deal Analysis")

# ── Highlighted extras (5, 7) ────────────────────────────────────────────────

st.markdown("### Go further")

col4, col5 = st.columns(2)

with col4:
    st.success(
        "**5 — Tax Impact**\n\n"
        "Multi-year tax projection using the real German §32a EStG formula — "
        "see the actual euro impact, not just the deductible amount."
    )
    st.page_link("pages/5_Tax_Impact.py", label="Go → Tax Impact")

with col5:
    st.success(
        "**7 — Deal Suggestions**\n\n"
        "No listing in mind yet? Browse real, currently-listed properties "
        "within your budget, ranked by Investment Score."
    )
    st.page_link("pages/7_Deal_Suggestions.py", label="Go → Deal Suggestions")

# ── Supporting tools (4, 6, 8, 9) ────────────────────────────────────────────

st.markdown("### More tools")

col6, col7, col8, col9 = st.columns(4)
with col6:
    st.page_link("pages/4_Rent_History_and_Forecast.py", label="4 — Rent History & Forecast")
    st.caption("How rent for this listing's area has trended, and a forecast forward.")
with col7:
    st.page_link("pages/6_Deal_Comparison.py", label="6 — Deal Comparison")
    st.caption("Every property you've analyzed, saved and compared side by side.")
with col8:
    st.page_link("pages/8_Interest_Rate_Forecast.py", label="8 — Interest Rate Forecast")
    st.caption("Where mortgage rates are likely headed, by fixed term.")
with col9:
    st.page_link("pages/9_Bank_Rates.py", label="9 — Bank Rates")
    st.caption("Real, current rate examples published by individual banks.")

# ── Footer ────────────────────────────────────────────────────────────────────

st.divider()
st.caption(
    "DealWise performs financial estimates only. "
    "Always consult a licensed financial advisor before purchasing property."
)
