"""DealWise — AI-powered German real estate investment analyzer.

Entry point. Uses st.navigation()/st.Page() (not the classic automatic
pages/ discovery) specifically so the sidebar's own labels can carry each
page's number ("3 — Deal Analysis") — the automatic pages/ mechanism always
strips a leading "N_" from a filename when generating its sidebar label, so
the number would otherwise only ever show inside each page's own st.title(),
never in the sidebar itself. Because of this, st.set_page_config() has been
removed from every pages/*.py file — it may only be called once per run,
here, before st.navigation() — see each page's own history for that change.
"""

import streamlit as st

st.set_page_config(
    page_title="DealWise",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Highlights the 3 most important pages (Deal Analysis, Tax Impact, Deal
# Suggestions) directly in the sidebar nav list, not just on the landing
# page — nth-child position is fixed by the st.navigation() list below:
# 1=Home, 2=Buying Power, 3=Object Check, 4=Deal Analysis, 5=Rent History,
# 6=Tax Impact, 7=Deal Comparison, 8=Deal Suggestions, 9=Interest Rate
# Forecast, 10=Bank Rates. stSidebarNavLink/stSidebarNavLinkContainer are
# Streamlit's own internal testids for each nav entry and its wrapper
# (verified against the installed build's JS bundle, not guessed) — both
# are targeted, with nth-child on each AND on their nested/parent
# combination, since it isn't observable from here which element is the
# real direct sibling in the rendered DOM. Internal implementation
# details that could change in a future Streamlit version, in which case
# this block just quietly stops matching anything (no error, no highlight).
st.markdown(
    """
    <style>
    [data-testid="stSidebarNavLinkContainer"]:nth-child(4),
    [data-testid="stSidebarNavLinkContainer"]:nth-child(4) [data-testid="stSidebarNavLink"],
    [data-testid="stSidebarNavLink"]:nth-child(4),
    li:nth-child(4) [data-testid="stSidebarNavLink"] {
        background-color: #FCF1DC !important; border-radius: 8px;
    }
    [data-testid="stSidebarNavLinkContainer"]:nth-child(6),
    [data-testid="stSidebarNavLinkContainer"]:nth-child(6) [data-testid="stSidebarNavLink"],
    [data-testid="stSidebarNavLink"]:nth-child(6),
    li:nth-child(6) [data-testid="stSidebarNavLink"] {
        background-color: #FBEAE2 !important; border-radius: 8px;
    }
    [data-testid="stSidebarNavLinkContainer"]:nth-child(8),
    [data-testid="stSidebarNavLinkContainer"]:nth-child(8) [data-testid="stSidebarNavLink"],
    [data-testid="stSidebarNavLink"]:nth-child(8),
    li:nth-child(8) [data-testid="stSidebarNavLink"] {
        background-color: #F3EAF8 !important; border-radius: 8px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _card(color: str, title: str, description: str) -> None:
    """A colored info card — reserved for the same 3 pages highlighted in
    the sidebar (see the CSS block above), so the landing page and the
    sidebar agree on what's "important". Single-column, not multi-column:
    an earlier version spread these across st.columns() rows, which read
    as scattered rather than a single clear list to skim top to bottom."""
    st.markdown(
        f"""
        <div style="background:{color}; border-radius:12px; padding:16px 20px; margin-bottom:6px;">
            <div style="font-weight:600; font-size:1.05rem; margin-bottom:6px; color:#1B2733;">
                {title}
            </div>
            <div style="font-size:0.92rem; color:#3A4A58; line-height:1.5;">
                {description}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def home() -> None:
    st.title("DealWise")
    st.subheader("AI-powered German real estate investment analyzer")

    st.markdown(
        """
        **One question, answered from every angle.**

        > *Should I buy this investment property?*

        ---
        """
    )

    st.page_link("pages/1_Buying_Power.py", label="1 — Buying Power")
    st.caption("How much bank financing can you realistically get?")

    st.page_link("pages/2_Object_Check.py", label="2 — Object Check")
    st.caption(
        "Paste a Kleinanzeigen, immobilien.de, or Quoka.de listing URL — "
        "other sites (ImmoScout24, Immowelt) can be entered manually."
    )

    _card(
        "#FCF1DC",
        "3 — Deal Analysis",
        "The full picture: Investment Score, monthly cash flow, 10-year "
        "equity projection, and a plain-language AI summary.",
    )
    st.page_link("pages/3_Deal_Analysis.py", label="Start → Deal Analysis")

    st.page_link("pages/4_Rent_History_and_Forecast.py", label="4 — Rent History & Forecast")
    st.caption("How rent for this listing's area has trended, and a forecast forward.")

    _card(
        "#FBEAE2",
        "5 — Tax Impact",
        "Multi-year tax projection using the real German §32a EStG formula — "
        "the actual euro impact, not just the deductible amount.",
    )
    st.page_link("pages/5_Tax_Impact.py", label="Go → Tax Impact")

    st.page_link("pages/6_Deal_Comparison.py", label="6 — Deal Comparison")
    st.caption("Every property you've analyzed, saved and compared side by side.")

    _card(
        "#F3EAF8",
        "7 — Deal Suggestions",
        "No listing in mind yet? Browse real, currently-listed properties "
        "within your budget, ranked by Investment Score.",
    )
    st.page_link("pages/7_Deal_Suggestions.py", label="Go → Deal Suggestions")

    st.page_link("pages/8_Interest_Rate_Forecast.py", label="8 — Interest Rate Forecast")
    st.caption("Where mortgage rates are likely headed, by fixed term.")

    st.page_link("pages/9_Bank_Rates.py", label="9 — Bank Rates")
    st.caption("Real, current rate examples published by individual banks.")

    st.divider()
    st.caption(
        "DealWise performs financial estimates only. "
        "Always consult a licensed financial advisor before purchasing property."
    )


pg = st.navigation(
    [
        st.Page(home, title="Home", icon="🏠", default=True),
        st.Page("pages/1_Buying_Power.py", title="1 — Buying Power"),
        st.Page("pages/2_Object_Check.py", title="2 — Object Check"),
        st.Page("pages/3_Deal_Analysis.py", title="3 — Deal Analysis"),
        st.Page("pages/4_Rent_History_and_Forecast.py", title="4 — Rent History & Forecast"),
        st.Page("pages/5_Tax_Impact.py", title="5 — Tax Impact"),
        st.Page("pages/6_Deal_Comparison.py", title="6 — Deal Comparison"),
        st.Page("pages/7_Deal_Suggestions.py", title="7 — Deal Suggestions"),
        st.Page("pages/8_Interest_Rate_Forecast.py", title="8 — Interest Rate Forecast"),
        st.Page("pages/9_Bank_Rates.py", title="9 — Bank Rates"),
    ]
)
pg.run()
