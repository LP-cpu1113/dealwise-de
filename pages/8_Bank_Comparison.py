"""Phase 2 — Bank rate comparison table.

Shows each bank's own published PAngV representative example. Not a uniform
term ladder like Step 1's ASSUMED_INTEREST_RATES — each bank publishes only
one (or a few) example(s), at whatever term and loan conditions they chose.
See phase2/bank_comparison/scraper.py for the full rationale.
"""

from __future__ import annotations

import streamlit as st

from phase2.bank_comparison.scraper import get_bank_rates
from utils.formatting import format_percentage

st.set_page_config(page_title="Bank Comparison — DealWise", page_icon="🏠", layout="wide")
st.title("Bank Rate Comparison")
st.caption("Real, current mortgage rate examples — refreshed at most once a month.")

st.warning(
    "These rates are **not directly comparable** — each bank publishes one legally "
    "required example (PAngV) at its own term, loan amount, and LTV. Differences "
    "partly reflect those conditions, not just pricing. Treat this as a starting "
    "point for shopping around, not a final answer."
)

force_refresh = st.button("Refresh now (normally updates automatically once a month)")

with st.spinner("Loading bank rates..."):
    rates, scraped_at = get_bank_rates(force_refresh=force_refresh)

st.caption(f"Last updated: {scraped_at.strftime('%Y-%m-%d %H:%M UTC')}")

if not rates:
    st.info("No bank rates available right now — try refreshing.")
else:
    st.table(
        [
            {
                "Bank": r.bank,
                "Term": r.term_label,
                "Sollzins": format_percentage(r.sollzins, decimals=2),
                "Effective rate": format_percentage(r.effective_rate, decimals=2),
                "Conditions": r.conditions,
            }
            for r in rates
        ]
    )

with st.expander("Banks not shown, and why"):
    st.markdown(
        "- **ING** — rate example is rendered by a JavaScript calculator widget, "
        "not published as static text — too fragile to scrape reliably.\n"
        "- **DKB** — operates as a broker across 500+ partner lenders and doesn't "
        "publish its own fixed representative example.\n"
        "- **Deutsche Bank** — no current representative example could be found "
        "directly on their own site (only outdated figures from other sources)."
    )

if rates:
    sources = "  \n".join(f"[{r.bank}]({r.source_url})" for r in {r.bank: r for r in rates}.values())
    st.caption(
        f"Methodology: each bank's own legally required (PAngV) representative "
        f"example, scraped directly from its own page — not a survey or index. "
        f"Sample size: {len(rates)} published examples across "
        f"{len({r.bank for r in rates})} banks.  \nSources:  \n{sources}"
    )
