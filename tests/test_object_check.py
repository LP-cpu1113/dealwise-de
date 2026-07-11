import pytest

from core.models import BuyingPowerResult, ListingData
from core.object_check import (
    check_object,
    classify_affordability,
    estimate_market_rent,
    estimate_purchase_costs,
)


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


def test_estimate_purchase_costs_known_bundesland():
    costs = estimate_purchase_costs(279000.0, "Berlin")

    assert costs.grunderwerbsteuer == pytest.approx(279000 * 0.06)
    assert costs.notary_costs == pytest.approx(279000 * 0.01)
    assert costs.grundbuch_costs == pytest.approx(279000 * 0.005)
    assert costs.makler_costs == pytest.approx(279000 * 0.0357)
    assert costs.total_purchase_costs == pytest.approx(
        costs.grunderwerbsteuer + costs.notary_costs + costs.grundbuch_costs + costs.makler_costs
    )


def test_estimate_purchase_costs_unknown_bundesland_uses_default():
    known_default = estimate_purchase_costs(100000.0, None)
    explicit_default = estimate_purchase_costs(100000.0, "not-a-real-state")

    assert known_default.grunderwerbsteuer == explicit_default.grunderwerbsteuer == pytest.approx(100000 * 0.055)


def test_estimate_purchase_costs_skips_makler_fee_when_provisionsfrei():
    """Real example found: a listing stated "keine Provision, courtagefrei"
    but the default MAKLER_RATE would have overstated its total purchase
    cost by ~6.400€ on a 180.000€ purchase if this weren't respected."""
    costs = estimate_purchase_costs(180000.0, "Berlin", is_provisionsfrei=True)
    assert costs.makler_costs == 0.0

    normal_costs = estimate_purchase_costs(180000.0, "Berlin", is_provisionsfrei=False)
    assert normal_costs.makler_costs == pytest.approx(180000 * 0.0357)


def test_classify_affordability_boundaries():
    """Borderline is a BORDERLINE_OVERAGE_FRACTION (10%) cushion above
    max_safe_price, not a separately-input aggressive limit."""
    bp = _buying_power(max_safe_price=300000)

    assert classify_affordability(300000, bp) == "possible"
    assert classify_affordability(300001, bp) == "borderline"
    assert classify_affordability(330000, bp) == "borderline"
    assert classify_affordability(330001, bp) == "too_expensive"


def test_check_object_raises_on_missing_price():
    listing = ListingData(source_url="x", source_site="manual", purchase_price=None)
    with pytest.raises(ValueError):
        check_object(listing, _buying_power())


def test_check_object_end_to_end_verdict():
    listing = ListingData(
        source_url="x", source_site="kleinanzeigen.de", purchase_price=279000.0, bundesland="Berlin"
    )
    result = check_object(listing, _buying_power(max_safe_price=370000))

    assert result.verdict == "possible"
    assert result.listing is listing


def test_estimate_market_rent_prefers_listed_rent():
    listing = ListingData(
        source_url="x", source_site="manual", purchase_price=200000.0, living_area_sqm=60.0, listed_rent=900.0
    )
    assert estimate_market_rent(listing) == 900.0


def test_estimate_market_rent_falls_back_to_bundesland_average():
    listing = ListingData(
        source_url="x", source_site="manual", purchase_price=200000.0, living_area_sqm=60.0, bundesland="Berlin"
    )
    rent = estimate_market_rent(listing)

    assert rent == pytest.approx(60.0 * 17.86)


def test_estimate_market_rent_last_resort_yield_when_area_unknown():
    listing = ListingData(source_url="x", source_site="manual", purchase_price=200000.0)
    rent = estimate_market_rent(listing)

    assert rent == pytest.approx(200000.0 * 0.04 / 12)


def test_estimate_market_rent_none_when_nothing_known():
    listing = ListingData(source_url="x", source_site="manual")
    assert estimate_market_rent(listing) is None
