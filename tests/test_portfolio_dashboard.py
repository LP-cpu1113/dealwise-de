import pytest

from core.models import DealAnalysisResult, InvestmentScoreBreakdown, ListingData
from phase2.portfolio_dashboard.models import PortfolioEntry
from utils.session_state import add_to_portfolio, get_portfolio, remove_from_portfolio


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Each test gets its own throwaway SQLite file, so tests never share
    state with each other or with a real data/dealwise.db on disk."""
    monkeypatch.setattr("core.db.DB_PATH", tmp_path / "test.db")


def _entry(label: str, score: float = 50.0) -> PortfolioEntry:
    return PortfolioEntry(
        label=label,
        added_at="2026-07-04T12:00:00+00:00",
        listing=ListingData(source_url="test", source_site="manual", purchase_price=300000.0),
        deal_analysis=DealAnalysisResult(
            investment_score=InvestmentScoreBreakdown(
                cash_flow_score=score, financing_score=score, tax_efficiency_score=score,
                risk_score=score, deal_quality_score=score, total_score=score,
            ),
            bankability_ltv_tier=80, monthly_cash_flow=100.0, tax_estimate_year1=-1000.0,
            equity_after_10_years=50000.0, break_even_rent=1000.0, refinancing_risk="low",
            loan_amount=200000.0, interest_rate=0.04, monthly_rent=1200.0,
            monthly_mortgage_payment=900.0, hausgeld_monthly=200.0, hausgeld_net_monthly=40.0,
            insurance_monthly=20.0, afa_year1=3000.0, mortgage_interest_year1=8000.0,
        ),
    )


def test_empty_portfolio_by_default():
    assert get_portfolio() == []


def test_add_and_get_portfolio():
    add_to_portfolio(_entry("Property A"))
    add_to_portfolio(_entry("Property B"))
    portfolio = get_portfolio()
    assert [e.label for e in portfolio] == ["Property A", "Property B"]


def test_added_entries_get_an_id_assigned():
    add_to_portfolio(_entry("Property A"))
    portfolio = get_portfolio()
    assert portfolio[0].id is not None


def test_remove_from_portfolio():
    add_to_portfolio(_entry("Property A"))
    add_to_portfolio(_entry("Property B"))
    portfolio = get_portfolio()
    remove_from_portfolio(portfolio[0].id)
    remaining = get_portfolio()
    assert [e.label for e in remaining] == ["Property B"]


def test_remove_unknown_id_is_a_no_op():
    add_to_portfolio(_entry("Property A"))
    remove_from_portfolio(999999)
    assert len(get_portfolio()) == 1


def test_portfolio_persists_across_separate_reads():
    """Simulates surviving a browser refresh: a fresh get_portfolio() call
    (a new SQLite connection under the hood) still sees prior writes."""
    add_to_portfolio(_entry("Property A"))
    first_read = get_portfolio()
    second_read = get_portfolio()
    assert [e.label for e in first_read] == [e.label for e in second_read] == ["Property A"]


def test_a_stale_row_from_an_old_schema_is_skipped_not_a_hard_crash():
    """Real incident (2026-07-08): hausgeld_net_monthly was added to
    DealAnalysisResult mid-session. Rows saved before that change no longer
    match the model, and model_validate_json() raises — one old row must not
    take down the whole Deal Comparison page for every other, valid row."""
    from core.db import get_connection

    add_to_portfolio(_entry("Valid entry"))
    conn = get_connection()
    try:
        conn.execute("INSERT INTO portfolio_entries (data) VALUES (?)", ('{"label": "old, incompatible row"}',))
        conn.commit()
    finally:
        conn.close()

    portfolio = get_portfolio()
    assert [e.label for e in portfolio] == ["Valid entry"]
