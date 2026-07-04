"""Multi-year Anlage V (Einkünfte aus Vermietung und Verpachtung) projection.

Extends Step 3's single-year tax_estimate_year1 (core/deal_analysis.py) across
several years and converts the deductible result into an actual euro tax
impact via the household's marginal rate — Step 3 only ever showed the
deductible amount itself, not what it's actually worth in tax terms.

Simplifications, kept consistent with the rest of the app's already-flat
per-sqm cost assumptions:
  - Rental income, Hausgeld, insurance, and maintenance are held flat across
    years (no rent growth, no inflation on costs).
  - The marginal tax rate is computed once (year 1) and held constant. For a
    rental loss/profit much smaller than total household income this rarely
    crosses a tax bracket boundary — if it does, later years are slightly
    off. Not corrected here.
  - Gross annual household income stands in for zvE (taxable income) — see
    income_tax.py's own docstring for what that skips (Werbungskostenpauschale,
    Sonderausgaben, etc.).
"""

from __future__ import annotations

from config.settings import AFA_RATE_POST_1924, AFA_RATE_PRE_1925, LAND_VALUE_RATIO
from phase2.tax_module.income_tax import marginal_tax_rate
from phase2.tax_module.models import AnlageVYear


def _remaining_balance(loan_amount: float, tilgung_rate: float, interest_rate: float, months: int) -> float:
    """Standard annuity remaining-balance formula — same one used by
    core.deal_analysis.calculate_equity_after_n_years, kept local here since
    this module needs it per-year rather than only at a single horizon."""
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


def project_anlage_v(
    purchase_price: float,
    year_built: int | None,
    annual_rental_income: float,
    loan_amount: float,
    interest_rate: float,
    tilgung_rate: float,
    hausgeld_annual: float,
    insurance_annual: float,
    maintenance_annual: float,
    annual_gross_household_income: float,
    splitting: bool = False,
    years: int = 10,
) -> list[AnlageVYear]:
    afa_rate = AFA_RATE_PRE_1925 if year_built and year_built < 1925 else AFA_RATE_POST_1924
    depreciable_base = purchase_price * (1 - LAND_VALUE_RATIO)
    afa = depreciable_base * afa_rate

    tax_rate = marginal_tax_rate(annual_gross_household_income, splitting=splitting)
    annual_payment = loan_amount * (tilgung_rate + interest_rate)

    rows = []
    for year in range(1, years + 1):
        balance_start = _remaining_balance(loan_amount, tilgung_rate, interest_rate, (year - 1) * 12)
        balance_end = _remaining_balance(loan_amount, tilgung_rate, interest_rate, year * 12)
        principal_paid = balance_start - balance_end
        mortgage_interest = max(annual_payment - principal_paid, 0.0)

        taxable_result = (
            annual_rental_income - afa - mortgage_interest - hausgeld_annual - insurance_annual - maintenance_annual
        )
        rows.append(
            AnlageVYear(
                year=year,
                rental_income=annual_rental_income,
                afa=afa,
                mortgage_interest=mortgage_interest,
                hausgeld=hausgeld_annual,
                insurance=insurance_annual,
                maintenance=maintenance_annual,
                taxable_result=taxable_result,
                tax_impact=taxable_result * tax_rate,
            )
        )
    return rows
