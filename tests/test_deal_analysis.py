import pytest

from core.deal_analysis import (
    analyze_deal,
    calculate_bankability,
    calculate_break_even_rent,
    calculate_monthly_cash_flow,
    calculate_refinancing_risk,
    calculate_tax_estimate_year1,
    score_cash_flow,
    score_deal_quality,
    score_financing,
    score_tax_efficiency,
)
from core.models import BuyingPowerResult, ListingData, ObjectCheckResult, PurchaseCosts
from core.object_check import check_object


def _buying_power(**overrides) -> BuyingPowerResult:
    defaults = dict(
        bank_likely_limit=330000,
        max_safe_price=370000,
        recommended_search_min=314500,
        recommended_search_max=370000,
        monthly_payment_for_max_loan=1155,
        total_monthly_expenses=200,
        remaining_balance_at_refinancing=300000,
        total_available_equity=40000,
        tilgung_rate=0.01,
        fixed_rate_term_years=10,
    )
    defaults.update(overrides)
    return BuyingPowerResult(**defaults)


def test_calculate_bankability_tiers():
    assert calculate_bankability(purchase_price=100000, available_equity=20000) == 80   # 80% financed
    assert calculate_bankability(purchase_price=100000, available_equity=15000) == 90   # 85% financed
    assert calculate_bankability(purchase_price=100000, available_equity=5000) == 100   # 95% financed
    assert calculate_bankability(purchase_price=100000, available_equity=0) == 100      # exactly 100% financed
    assert calculate_bankability(purchase_price=100000, available_equity=-5000) == 110  # financing costs beyond price too


def test_calculate_refinancing_risk_combinations():
    assert calculate_refinancing_risk(fixed_rate_term_years=30, ltv_tier=80) == "low"
    assert calculate_refinancing_risk(fixed_rate_term_years=15, ltv_tier=80) == "medium"
    assert calculate_refinancing_risk(fixed_rate_term_years=10, ltv_tier=100) == "high"


def test_calculate_refinancing_risk_is_low_if_little_balance_remains():
    """A high enough Tilgung rate can nearly (or fully) amortize the loan
    before the fixed term ends — too little left to meaningfully refinance,
    so LTV stops mattering. Uses an absolute euro balance, not a percentage
    of the original loan: 10% of an €800k loan is still real exposure."""
    assert calculate_refinancing_risk(fixed_rate_term_years=10, ltv_tier=100, remaining_balance_at_term=0.0) == "low"
    assert calculate_refinancing_risk(fixed_rate_term_years=10, ltv_tier=100, remaining_balance_at_term=1800.0) == "low"
    assert calculate_refinancing_risk(fixed_rate_term_years=10, ltv_tier=100, remaining_balance_at_term=80000.0) == "high"


def test_calculate_monthly_cash_flow():
    cash_flow = calculate_monthly_cash_flow(
        rent=1500, mortgage_payment=900, hausgeld_net=40, insurance=20
    )
    assert cash_flow == 1500 - 900 - 40 - 20


def test_calculate_break_even_rent():
    assert calculate_break_even_rent(mortgage_payment=900, hausgeld_net=40, insurance=20) == 960


def test_calculate_tax_estimate_year1_pre_1925_uses_higher_afa_rate():
    old = calculate_tax_estimate_year1(
        purchase_price=200000, year_built=1900, annual_rental_income=12000,
        mortgage_interest_year1=5000, hausgeld_net_annual=400, insurance_annual=200,
    )
    new = calculate_tax_estimate_year1(
        purchase_price=200000, year_built=2000, annual_rental_income=12000,
        mortgage_interest_year1=5000, hausgeld_net_annual=400, insurance_annual=200,
    )
    # Higher AfA rate for pre-1925 buildings -> larger deduction -> lower (more negative) result
    assert old < new


def test_score_functions_are_clamped_0_to_100():
    assert score_cash_flow(-100000) == 0
    assert score_cash_flow(100000) == 100
    assert score_financing(200) == 0
    assert score_financing(80) == 100
    assert score_tax_efficiency(-1_000_000) == 100
    assert score_tax_efficiency(1_000_000) == 0


def test_score_deal_quality_neutral_at_market_value():
    assert score_deal_quality(listing_price=300000, estimated_market_value=300000) == 50


def test_score_deal_quality_rewards_underpriced_listings():
    underpriced = score_deal_quality(listing_price=250000, estimated_market_value=300000)
    overpriced = score_deal_quality(listing_price=350000, estimated_market_value=300000)
    assert underpriced > 50 > overpriced


def test_analyze_deal_end_to_end_with_known_listing():
    """Regression test pinned to the real Kleinanzeigen listing used throughout
    manual verification this session (Berlin Schöneberg, 279k, 72sqm, 1895)."""
    listing = ListingData(
        source_url="test", source_site="kleinanzeigen.de", purchase_price=279000.0,
        living_area_sqm=72.0, rooms=3.0, year_built=1895, energy_class="D",
        location="Berlin", hausgeld=356.0,
    )
    buying_power = _buying_power()
    costs = PurchaseCosts(
        grunderwerbsteuer=15345.0, notary_costs=2790.0, grundbuch_costs=1395.0, makler_costs=9960.3,
        total_purchase_costs=29490.3,
    )
    object_check = ObjectCheckResult(listing=listing, purchase_costs=costs, verdict="possible")

    result = analyze_deal(listing, object_check, buying_power, monthly_rent=930.0)

    assert result.bankability_ltv_tier == 100
    assert result.monthly_cash_flow == pytest.approx(-351.03, abs=0.5)
    assert result.refinancing_risk == "high"
    assert 0 <= result.investment_score.total_score <= 100


def test_analyze_deal_raises_if_check_object_never_validated_price():
    """check_object() is the gate that guarantees purchase_price is set before
    an ObjectCheckResult can exist — verify that gate actually raises."""
    listing = ListingData(source_url="x", source_site="manual", purchase_price=None)
    with pytest.raises(ValueError):
        check_object(listing, _buying_power())
