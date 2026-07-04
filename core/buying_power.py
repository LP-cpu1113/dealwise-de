"""Step 1 — Buying Power.

Computes how much property a user can safely finance based on income,
existing obligations, savings, and chosen mortgage parameters.
"""

from __future__ import annotations

from config.settings import AFFORDABILITY_RATIO, MAX_LOAN_MULTIPLIER, SEARCH_RANGE_LOWER_FRACTION
from core.deal_analysis import ltv_tier_from_ratio
from core.models import BuyingPowerInputs, BuyingPowerResult
from core.rate_calibration import get_calibrated_rate


def calculate_buying_power(inputs: BuyingPowerInputs) -> BuyingPowerResult:
    """Main entry point for Step 1.

    Pipeline:
      1. Combine household net income (own + partner).
      2. Subtract existing loan payments to get adjusted disposable income.
      3. Apply the 35% affordability rule -> max monthly mortgage payment.
      4. Apply the 110x net monthly income rule -> hard loan cap.
      5. Convert the affordable monthly payment into a loan amount via the
         annuity formula, using the assumed rate for the chosen fixed-rate
         term and the chosen Tilgung rate.
      6. Add total available equity (cash savings + equity unlocked from
         other already-owned properties, e.g. via Nachbeleihung) to get
         total safe/aggressive prices.

    "Bank likely limit" is the loan only (what the bank would lend). "Max
    safe price" and "Aggressive limit" are total property prices — loan +
    the buyer's total available equity.
    """
    household_income = _combine_household_income(inputs)
    adjusted_income = max(household_income - inputs.existing_loan_payments, 0.0)

    standard_monthly_payment = _max_monthly_payment(adjusted_income)
    topped_up_monthly_payment = standard_monthly_payment + inputs.max_monthly_topup

    income_cap = _max_loan_from_income(household_income)
    total_equity = inputs.available_savings + inputs.equity_from_other_properties

    standard_loan = _solve_loan_amount(
        standard_monthly_payment, inputs.tilgung_rate, inputs.fixed_rate_term_years, total_equity, income_cap
    )
    aggressive_loan = _solve_loan_amount(
        topped_up_monthly_payment, inputs.tilgung_rate, inputs.fixed_rate_term_years, total_equity, income_cap
    )

    bank_likely_limit = standard_loan
    max_safe_price = standard_loan + total_equity
    aggressive_limit = aggressive_loan + total_equity

    return BuyingPowerResult(
        max_safe_price=max_safe_price,
        aggressive_limit=aggressive_limit,
        bank_likely_limit=bank_likely_limit,
        recommended_search_min=max_safe_price * SEARCH_RANGE_LOWER_FRACTION,
        recommended_search_max=max_safe_price,
        total_available_equity=total_equity,
        tilgung_rate=inputs.tilgung_rate,
        fixed_rate_term_years=inputs.fixed_rate_term_years,
    )


def _combine_household_income(inputs: BuyingPowerInputs) -> float:
    """Own net salary + partner net salary (if provided)."""
    return inputs.net_monthly_salary + (inputs.partner_net_salary or 0.0)


def _max_monthly_payment(adjusted_income: float) -> float:
    """35% affordability rule applied to adjusted income."""
    return adjusted_income * AFFORDABILITY_RATIO


def _max_loan_from_income(monthly_income: float) -> float:
    """110x net monthly income cap."""
    return monthly_income * MAX_LOAN_MULTIPLIER


def _solve_loan_amount(
    monthly_payment: float, tilgung_rate: float, term_years: int, equity: float, income_cap: float
) -> float:
    """The rate depends on the LTV tier, which depends on the loan we're
    solving for — so this fixed-point-iterates: price at a tier, see which
    tier the resulting loan actually lands in, repeat until stable. A higher
    assumed tier means a higher rate means a smaller loan means a lower
    actual ratio, so this is monotonic and converges in a few steps."""
    tier = 80
    loan = 0.0
    for _ in range(6):
        rate = get_calibrated_rate(term_years, tier)
        loan = min(_monthly_payment_to_loan_amount(monthly_payment, tilgung_rate, rate), income_cap)
        price = loan + equity
        actual_ratio = loan / price if price > 0 else 0.0
        new_tier = ltv_tier_from_ratio(actual_ratio)
        if new_tier == tier:
            break
        tier = new_tier
    return loan


def _monthly_payment_to_loan_amount(
    monthly_payment: float, tilgung_rate: float, interest_rate: float
) -> float:
    """German annuity mortgages fix the monthly rate at
    loan * (interest_rate + tilgung_rate) / 12, so inverting gives the loan
    a given affordable monthly payment can support."""
    annual_rate = tilgung_rate + interest_rate
    if annual_rate <= 0:
        return 0.0
    return monthly_payment * 12 / annual_rate
