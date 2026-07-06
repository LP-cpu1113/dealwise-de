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
    **One question. Three steps.**

    > *Should I buy this investment property?*

    ---
    """
)

# ── Step cards ────────────────────────────────────────────────────────────────

col1, col2, col3 = st.columns(3)

with col1:
    st.info(
        "**Step 1 — Buying Power**\n\n"
        "Find out how much bank financing you can realistically get "
        "based on your income and existing obligations."
    )
    st.page_link("pages/1_Buying_Power.py", label="Start → Buying Power")

with col2:
    st.info(
        "**Step 2 — Object Check**\n\n"
        "Paste an Immowelt or ImmoScout URL. We scrape the listing "
        "and instantly compare it against your buying power."
    )
    st.page_link("pages/2_Object_Check.py", label="Start → Object Check")

with col3:
    st.info(
        "**Step 3 — Deal Analysis**\n\n"
        "Full investment score, monthly cash flow, 10-year equity "
        "projection, and plain-language AI summary."
    )
    st.page_link("pages/6_Deal_Analysis.py", label="Start → Deal Analysis")

# ── Footer ────────────────────────────────────────────────────────────────────

st.divider()
st.caption(
    "DealWise performs financial estimates only. "
    "Always consult a licensed financial advisor before purchasing property."
)
