from config.settings import ASSUMED_INTEREST_RATES
from core.buying_power import calculate_buying_power
from core.deal_analysis import ltv_tier_from_ratio
from core.models import BuyingPowerInputs


def test_basic_case_matches_hand_calculation():
    """3500 salary, 200 existing loan, 40k savings, 10y/1% -> 277.2k loan (bank
    likely limit) + 40k savings = 317.2k max safe price. Verified by hand:
    adjusted_income = 3300, 35% = 1155/month. The resulting loan lands at an
    ~87% LTV (90% pricing tier, 4.0% rate for a 10y term), not the 80% tier,
    so the rate used is 0.01 + 0.04 = 0.05: loan = 1155*12/0.05 = 277200."""
    inputs = BuyingPowerInputs(
        net_monthly_salary=3500,
        existing_loan_payments=200,
        available_savings=40000,
        max_monthly_topup=0,
        fixed_rate_term_years=10,
        tilgung_rate=0.01,
    )
    result = calculate_buying_power(inputs)

    assert result.bank_likely_limit == 277200
    assert result.max_safe_price == 317200
    assert result.recommended_search_max == 317200
    assert result.recommended_search_min == 317200 * 0.85


def test_topup_increases_aggressive_limit_only():
    no_topup = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, max_monthly_topup=0)
    )
    with_topup = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, max_monthly_topup=500)
    )

    assert with_topup.aggressive_limit > no_topup.aggressive_limit
    assert with_topup.bank_likely_limit == no_topup.bank_likely_limit
    assert with_topup.max_safe_price == no_topup.max_safe_price


def test_partner_income_is_combined():
    solo = calculate_buying_power(BuyingPowerInputs(net_monthly_salary=3000, available_savings=0))
    combined = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3000, partner_net_salary=2000, available_savings=0)
    )

    assert combined.bank_likely_limit > solo.bank_likely_limit


def test_income_multiplier_caps_very_high_affordability():
    """A tiny existing_loan_payments relative to a huge income shouldn't let
    the 35% affordability payment blow past the 110x income hard cap."""
    inputs = BuyingPowerInputs(net_monthly_salary=20000, available_savings=0, tilgung_rate=0.01)
    result = calculate_buying_power(inputs)

    income_cap = 20000 * 110
    assert result.bank_likely_limit <= income_cap


def test_higher_tilgung_rate_reduces_loan_capacity():
    """A higher amortization rate means more of the same monthly payment
    goes to principal, so less loan fits the same affordable payment."""
    low_tilgung = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=0, tilgung_rate=0.01)
    )
    high_tilgung = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=0, tilgung_rate=0.03)
    )

    assert high_tilgung.bank_likely_limit < low_tilgung.bank_likely_limit


def test_carries_forward_inputs_for_step3():
    inputs = BuyingPowerInputs(
        net_monthly_salary=3500, available_savings=40000, tilgung_rate=0.02, fixed_rate_term_years=15
    )
    result = calculate_buying_power(inputs)

    assert result.total_available_equity == 40000
    assert result.tilgung_rate == 0.02
    assert result.fixed_rate_term_years == 15


def test_equity_from_other_properties_adds_to_total_equity():
    inputs = BuyingPowerInputs(
        net_monthly_salary=3500, available_savings=40000, equity_from_other_properties=60000
    )
    result = calculate_buying_power(inputs)

    assert result.total_available_equity == 100000
    assert result.max_safe_price == result.bank_likely_limit + 100000


def test_low_equity_lands_in_a_pricier_ltv_tier():
    """No savings at all means the whole loan is the price -> 100% LTV ->
    the most expensive tier this module can reach (never 110%, since Step 1
    never models financing beyond the purchase price itself)."""
    inputs = BuyingPowerInputs(net_monthly_salary=3500, available_savings=0, fixed_rate_term_years=20, tilgung_rate=0.02)
    result = calculate_buying_power(inputs)

    actual_ratio = result.bank_likely_limit / result.max_safe_price
    assert ltv_tier_from_ratio(actual_ratio) == 100


def test_high_equity_stays_in_cheapest_ltv_tier():
    """Plenty of savings relative to the loan needed keeps LTV at/below 80%,
    so the cheapest rate tier applies."""
    inputs = BuyingPowerInputs(net_monthly_salary=3500, available_savings=400000, fixed_rate_term_years=20, tilgung_rate=0.02)
    result = calculate_buying_power(inputs)

    actual_ratio = result.bank_likely_limit / result.max_safe_price
    assert ltv_tier_from_ratio(actual_ratio) == 80


def test_lower_ltv_tier_uses_a_cheaper_rate():
    """Sanity check that the tiered table itself is monotonic: each LTV step
    up should never be cheaper than the one below it, for every term."""
    for rates_by_tier in ASSUMED_INTEREST_RATES.values():
        tiers = sorted(rates_by_tier)
        rates = [rates_by_tier[t] for t in tiers]
        assert rates == sorted(rates)
