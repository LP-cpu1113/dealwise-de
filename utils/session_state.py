"""st.session_state helpers for passing typed results between pages.

Streamlit's multipage apps share one session_state dict; these helpers keep
every page's read/write of that dict typed and centralized instead of using
raw string keys scattered across pages/*.py.

The portfolio functions are the one exception: they delegate to
phase2/portfolio_dashboard/storage.py (SQLite), not session_state, so saved
properties survive a browser refresh — unlike Steps 1-3's in-progress state.
"""

from __future__ import annotations

import streamlit as st

from core.models import BuyingPowerResult, ObjectCheckResult, DealAnalysisResult
from phase2.portfolio_dashboard import storage as _portfolio_storage
from phase2.portfolio_dashboard.models import PortfolioEntry

_BUYING_POWER_KEY = "buying_power_result"
_OBJECT_CHECK_KEY = "object_check_result"
_DEAL_ANALYSIS_KEY = "deal_analysis_result"


def get_buying_power() -> BuyingPowerResult | None:
    return st.session_state.get(_BUYING_POWER_KEY)


def set_buying_power(result: BuyingPowerResult) -> None:
    st.session_state[_BUYING_POWER_KEY] = result


def get_object_check() -> ObjectCheckResult | None:
    return st.session_state.get(_OBJECT_CHECK_KEY)


def set_object_check(result: ObjectCheckResult) -> None:
    st.session_state[_OBJECT_CHECK_KEY] = result


def get_deal_analysis() -> DealAnalysisResult | None:
    return st.session_state.get(_DEAL_ANALYSIS_KEY)


def set_deal_analysis(result: DealAnalysisResult) -> None:
    st.session_state[_DEAL_ANALYSIS_KEY] = result


def get_portfolio() -> list[PortfolioEntry]:
    return _portfolio_storage.get_all()


def add_to_portfolio(entry: PortfolioEntry) -> None:
    _portfolio_storage.add(entry)


def remove_from_portfolio(entry_id: int) -> None:
    _portfolio_storage.remove(entry_id)
