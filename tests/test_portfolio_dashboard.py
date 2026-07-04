from datetime import datetime, timezone

from core.models import DealAnalysisResult, InvestmentScoreBreakdown, ListingData
from phase2.portfolio_dashboard.models import PortfolioEntry
from utils.session_state import add_to_portfolio, get_portfolio, remove_from_portfolio


def _entry(label: str, score: float = 50.0) -> PortfolioEntry:
    return PortfolioEntry(
        label=label,
        added_at=datetime.now(timezone.utc),
        listing=ListingData(source_url="test", source_site="manual", purchase_price=300000.0),
        deal_analysis=DealAnalysisResult(
            investment_score=InvestmentScoreBreakdown(
                cash_flow_score=score, financing_score=score, tax_efficiency_score=score,
                risk_score=score, deal_quality_score=score, total_score=score,
            ),
            bankability_ltv_tier=80, monthly_cash_flow=100.0, tax_estimate_year1=-1000.0,
            equity_after_10_years=50000.0, break_even_rent=1000.0, refinancing_risk="low",
            loan_amount=200000.0, interest_rate=0.04, monthly_rent=1200.0,
        ),
    )


def test_empty_portfolio_by_default():
    import streamlit as st
    st.session_state.clear()
    assert get_portfolio() == []


def test_add_and_get_portfolio():
    import streamlit as st
    st.session_state.clear()
    add_to_portfolio(_entry("Property A"))
    add_to_portfolio(_entry("Property B"))
    portfolio = get_portfolio()
    assert [e.label for e in portfolio] == ["Property A", "Property B"]


def test_remove_from_portfolio():
    import streamlit as st
    st.session_state.clear()
    add_to_portfolio(_entry("Property A"))
    add_to_portfolio(_entry("Property B"))
    remove_from_portfolio(0)
    portfolio = get_portfolio()
    assert [e.label for e in portfolio] == ["Property B"]


def test_remove_out_of_range_index_is_a_no_op():
    import streamlit as st
    st.session_state.clear()
    add_to_portfolio(_entry("Property A"))
    remove_from_portfolio(5)
    assert len(get_portfolio()) == 1
