"""Step 1 — Buying Power.

Computes how much property a user can safely finance based on income, real
monthly expenses (including an already-owned property's own loan payment),
savings, and any usable equity unlocked from that already-owned property.
"""

from __future__ import annotations

from config.settings import (
    AFFORDABILITY_RATIO,
    MAX_LOAN_MULTIPLIER,
    NACHBELEIHUNG_LTV_CAP,
    RENTAL_INCOME_BANK_RECOGNITION,
    SEARCH_RANGE_LOWER_FRACTION,
)
from core.deal_analysis import ltv_tier_from_ratio
from core.models import BuyingPowerInputs, BuyingPowerResult
from core.rate_calibration import get_calibrated_rate


def calculate_buying_power(inputs: BuyingPowerInputs) -> BuyingPowerResult:
    """Main entry point for Step 1.

    Pipeline:
      1. Combine household net income (own + partner) with any recognized
         rental income from an already-owned property — banks only count
         RENTAL_INCOME_BANK_RECOGNITION of it, the same haircut Step 3 uses.
      2. Subtract every real monthly expense: existing loans, general
         living costs, and the other property's own loan payment (its
         value/remaining-loan don't belong here — those feed equity below).
      3. Apply the 35% affordability rule to what's left -> a ceiling on
         the monthly mortgage payment, used only to size the loan below
         (never shown directly — see monthly_payment_for_max_loan instead).
      4. Apply the 110x total-income rule -> hard loan cap. This can bind
         *below* what step 3's ceiling would otherwise allow.
      5. Convert that ceiling into a loan amount via the annuity formula,
         using the calibrated rate for the chosen fixed-rate term and
         Tilgung rate.
      6. Usable equity = cash savings + whatever of the other property's
         value isn't already tied up in its own remaining loan, capped at
         NACHBELEIHUNG_LTV_CAP (a bank won't lend against 100% of it).

    "Bank likely limit" is the loan only (what the bank would lend). "Max
    safe price" is the total property price — loan + total usable equity.
    monthly_payment_for_max_loan is computed FROM that final loan (via the
    annuity formula, forward), not the other way around — so it reflects
    what you'd actually pay even when the 110x income cap binds below the
    35%-affordability ceiling, rather than a theoretical number that might
    not apply to the loan actually offered.
    """
    total_income = _combine_income(inputs)
    total_expenses = _combine_expenses(inputs)
    disposable_income = max(total_income - total_expenses, 0.0)
    affordability_ceiling = disposable_income * AFFORDABILITY_RATIO

    income_cap = total_income * MAX_LOAN_MULTIPLIER
    total_equity = inputs.available_savings + _usable_equity_from_other_properties(inputs)

    loan, rate_used = _solve_loan_amount(
        affordability_ceiling, inputs.tilgung_rate, inputs.fixed_rate_term_years, total_equity, income_cap
    )

    max_safe_price = loan + total_equity
    monthly_payment_for_max_loan = loan * (inputs.tilgung_rate + rate_used) / 12
    remaining_balance = _remaining_balance(loan, inputs.tilgung_rate, rate_used, inputs.fixed_rate_term_years * 12)

    return BuyingPowerResult(
        bank_likely_limit=loan,
        max_safe_price=max_safe_price,
        recommended_search_min=max_safe_price * SEARCH_RANGE_LOWER_FRACTION,
        recommended_search_max=max_safe_price,
        monthly_payment_for_max_loan=monthly_payment_for_max_loan,
        total_monthly_expenses=total_expenses,
        remaining_balance_at_refinancing=remaining_balance,
        total_available_equity=total_equity,
        tilgung_rate=inputs.tilgung_rate,
        fixed_rate_term_years=inputs.fixed_rate_term_years,
        other_properties=inputs.other_properties,
    )


def _combine_income(inputs: BuyingPowerInputs) -> float:
    """Own + partner net salary, plus recognized rental income from every
    already-owned property (banks discount it, since a tenant can move out)."""
    household = inputs.net_monthly_salary + (inputs.partner_net_salary or 0.0)
    recognized_rent = sum(p.rental_income for p in inputs.other_properties) * RENTAL_INCOME_BANK_RECOGNITION
    return household + recognized_rent


def _combine_expenses(inputs: BuyingPowerInputs) -> float:
    """Real committed monthly obligations only — not a full Haushaltsrechnung
    living-cost estimate (no food/fuel/clothing here). Not the other
    properties' value or remaining loan balances either, which determine
    usable *equity* instead (see _usable_equity_from_other_properties).
    current_rent is kept separate from existing_loan_payments: rent isn't
    debt, but it still reduces disposable income until the purchase
    replaces it."""
    other_property_payments = sum(p.loan_payment for p in inputs.other_properties)
    return inputs.existing_loan_payments + inputs.current_rent + other_property_payments


def _usable_equity_from_other_properties(inputs: BuyingPowerInputs) -> float:
    """A bank will lend (Nachbeleihung) up to NACHBELEIHUNG_LTV_CAP of each
    property's value, minus whatever loan is already secured against it —
    summed across every property the buyer owns."""
    total = 0.0
    for p in inputs.other_properties:
        max_loanable = p.value * NACHBELEIHUNG_LTV_CAP
        total += max(max_loanable - p.remaining_loan, 0.0)
    return total


def _max_loan_from_income(monthly_income: float) -> float:
    """110x net monthly income cap."""
    return monthly_income * MAX_LOAN_MULTIPLIER


def _solve_loan_amount(
    monthly_payment: float, tilgung_rate: float, term_years: int, equity: float, income_cap: float
) -> tuple[float, float]:
    """The rate depends on the LTV tier, which depends on the loan we're
    solving for — so this fixed-point-iterates: price at a tier, see which
    tier the resulting loan actually lands in, repeat until stable. A higher
    assumed tier means a higher rate means a smaller loan means a lower
    actual ratio, so this is monotonic and converges in a few steps.
    Returns (loan, rate_used) — the caller needs the rate to project the
    remaining balance at the end of the fixation term with the same rate
    the loan was priced at."""
    tier = 80
    loan = 0.0
    rate = get_calibrated_rate(term_years, tier)
    for _ in range(6):
        rate = get_calibrated_rate(term_years, tier)
        loan = min(_monthly_payment_to_loan_amount(monthly_payment, tilgung_rate, rate), income_cap)
        price = loan + equity
        actual_ratio = loan / price if price > 0 else 0.0
        new_tier = ltv_tier_from_ratio(actual_ratio)
        if new_tier == tier:
            break
        tier = new_tier
    return loan, rate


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


def _remaining_balance(loan_amount: float, tilgung_rate: float, interest_rate: float, months: int) -> float:
    """Standard annuity remaining-balance formula — what's left to
    refinance (Anschlussfinanzierung) once the fixed-rate term ends. The
    same formula core.deal_analysis.calculate_equity_after_n_years and
    phase2.tax_module.projection use internally; kept local here too since
    this module needs the raw balance, not equity or a multi-year schedule."""
    if loan_amount <= 0:
        return 0.0
    monthly_payment = loan_amount * (tilgung_rate + interest_rate) / 12
    monthly_rate = interest_rate / 12
    if monthly_rate == 0:
        return max(loan_amount - monthly_payment * months, 0.0)
    balance = loan_amount * (1 + monthly_rate) ** months - monthly_payment * (
        ((1 + monthly_rate) ** months - 1) / monthly_rate
    )
    return max(balance, 0.0)
