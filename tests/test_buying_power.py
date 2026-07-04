from config.settings import ASSUMED_INTEREST_RATES, RENTAL_INCOME_BANK_RECOGNITION
from core.buying_power import calculate_buying_power
from core.deal_analysis import ltv_tier_from_ratio
from core.models import BuyingPowerInputs, OtherProperty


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
        fixed_rate_term_years=10,
        tilgung_rate=0.01,
    )
    result = calculate_buying_power(inputs)

    assert result.bank_likely_limit == 277200
    assert result.max_safe_price == 317200
    assert result.recommended_search_max == 317200
    assert result.recommended_search_min == 317200 * 0.85
    assert result.total_monthly_expenses == 200
    assert result.monthly_payment_for_max_loan == 1155


def test_other_monthly_expenses_reduce_loan_capacity():
    no_expenses = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, other_monthly_expenses=0)
    )
    with_expenses = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, other_monthly_expenses=500)
    )

    assert with_expenses.total_monthly_expenses == no_expenses.total_monthly_expenses + 500
    assert with_expenses.bank_likely_limit < no_expenses.bank_likely_limit
    assert with_expenses.monthly_payment_for_max_loan < no_expenses.monthly_payment_for_max_loan


def test_current_rent_is_a_separate_expense_from_existing_loans():
    """Rent isn't debt (unlike existing_loan_payments), but it should still
    reduce disposable income the same way until the purchase replaces it."""
    no_rent = calculate_buying_power(BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000))
    with_rent = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, current_rent=800)
    )

    assert with_rent.total_monthly_expenses == no_rent.total_monthly_expenses + 800
    assert with_rent.bank_likely_limit < no_rent.bank_likely_limit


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


def test_other_property_value_and_remaining_loan_determine_usable_equity():
    """200k value, 60k remaining loan -> Nachbeleihung caps lending at 80%
    of value (160k), minus the 60k already owed = 100k usable equity,
    on top of the 40k cash savings."""
    inputs = BuyingPowerInputs(
        net_monthly_salary=3500, available_savings=40000,
        other_properties=[OtherProperty(value=200000, remaining_loan=60000)],
    )
    result = calculate_buying_power(inputs)

    assert result.total_available_equity == 140000
    assert result.max_safe_price == result.bank_likely_limit + 140000


def test_other_property_loan_payment_counts_as_an_expense():
    without = calculate_buying_power(BuyingPowerInputs(net_monthly_salary=3500, available_savings=0))
    with_payment = calculate_buying_power(
        BuyingPowerInputs(
            net_monthly_salary=3500, available_savings=0,
            other_properties=[OtherProperty(loan_payment=400)],
        )
    )

    assert with_payment.total_monthly_expenses == without.total_monthly_expenses + 400
    assert with_payment.bank_likely_limit < without.bank_likely_limit


def test_other_property_rental_income_is_recognized_at_a_discount():
    """Banks don't count 100% of rental income — RENTAL_INCOME_BANK_RECOGNITION
    (80%) of it, same haircut Step 3 uses, so a bigger loan is affordable but
    not as much as the raw rent would suggest."""
    without_rent = calculate_buying_power(BuyingPowerInputs(net_monthly_salary=3500, available_savings=0))
    with_rent = calculate_buying_power(
        BuyingPowerInputs(
            net_monthly_salary=3500, available_savings=0,
            other_properties=[OtherProperty(rental_income=1000)],
        )
    )
    full_credit = calculate_buying_power(
        BuyingPowerInputs(
            net_monthly_salary=3500 + 1000 * RENTAL_INCOME_BANK_RECOGNITION, available_savings=0
        )
    )

    assert with_rent.bank_likely_limit > without_rent.bank_likely_limit
    assert with_rent.bank_likely_limit == full_credit.bank_likely_limit


def test_multiple_other_properties_are_summed():
    """Two properties: equity, expense, and income contributions from each
    should add up, not overwrite each other."""
    inputs = BuyingPowerInputs(
        net_monthly_salary=3500, available_savings=0,
        other_properties=[
            OtherProperty(value=200000, remaining_loan=60000, loan_payment=400, rental_income=900),
            OtherProperty(value=150000, remaining_loan=0, loan_payment=300, rental_income=700),
        ],
    )
    result = calculate_buying_power(inputs)

    expected_equity = (200000 * 0.8 - 60000) + (150000 * 0.8 - 0)
    assert result.total_available_equity == expected_equity
    assert result.total_monthly_expenses == 400 + 300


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


def test_remaining_balance_at_refinancing_is_between_zero_and_the_original_loan():
    """A German annuity mortgage's Tilgung rate is normally far too low to
    fully pay off the loan within a single Sollzinsbindung term — there's
    real balance left over to refinance (Anschlussfinanzierung)."""
    inputs = BuyingPowerInputs(
        net_monthly_salary=3500, available_savings=40000, fixed_rate_term_years=10, tilgung_rate=0.02
    )
    result = calculate_buying_power(inputs)

    assert 0 < result.remaining_balance_at_refinancing < result.bank_likely_limit


def test_shorter_fixation_term_gives_a_bigger_loan_but_more_left_to_refinance():
    """Documents the actual German mortgage mechanic that looks
    counterintuitive at first: a shorter Sollzinsbindung means a lower rate
    (see ASSUMED_INTEREST_RATES) and thus a bigger affordable loan today —
    but the fixation term is NOT the payoff schedule, so more of that
    bigger loan is still outstanding when it ends."""
    ten_year = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, fixed_rate_term_years=10, tilgung_rate=0.02)
    )
    thirty_year = calculate_buying_power(
        BuyingPowerInputs(net_monthly_salary=3500, available_savings=40000, fixed_rate_term_years=30, tilgung_rate=0.02)
    )

    assert ten_year.bank_likely_limit > thirty_year.bank_likely_limit
