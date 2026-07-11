"""Multi-year Anlage V (Einkünfte aus Vermietung und Verpachtung) projection.

Extends Step 3's single-year tax_estimate_year1 (core/deal_analysis.py) across
several years and converts the deductible result into an actual euro tax
impact via the household's marginal rate — Step 3 only ever showed the
deductible amount itself, not what it's actually worth in tax terms.

Applies ONLY to a property that's rented out (Vermietung) — every deduction
here (AfA, mortgage interest, Hausgeld, insurance against rental income) is
specific to Anlage V. None of it applies to a self-occupied (Eigennutzung)
home: there's no rental income to deduct against, and AfA on an
owner-occupied home isn't deductible under German tax law at all. See
pages/5_Tax_Impact.py for the explicit warning shown to the user.

`hausgeld_net_annual` is only the landlord's non-recoverable share of
Hausgeld (Instandhaltungsrücklage + Verwaltungskosten — see
HAUSGELD_LANDLORD_SHARE in config/settings.py and
research/hausgeld_tenant_landlord_split.md), not the full fee: rent is
Kaltmiete, so the tenant separately reimburses the rest via Nebenkosten,
which nets out against the recoverable share and isn't modeled as its own
income line here.

Simplifications:
  - Hausgeld and insurance are held flat across years (no inflation on
    costs) — the rest of the app already assumes flat per-sqm cost rates,
    kept consistent here.
  - Rental income can now grow year over year (see rent_growth_rates
    below) instead of being held flat — still a simplification (uses one
    real, sourced growth path, not a distribution of possible paths).
  - The mortgage interest rate can change once, at Anschlussfinanzierung
    (see refi_interest_rate below) — still just one rate, not a
    distribution.
  - The marginal tax rate is computed once (year 1) and held constant. For
    a rental loss/profit much smaller than total household income this
    rarely crosses a tax bracket boundary — if it does, later years are
    slightly off. Not corrected here.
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
    hausgeld_net_annual: float,
    insurance_annual: float,
    annual_gross_household_income: float,
    splitting: bool = False,
    years: int = 10,
    rent_growth_rates: list[float] | None = None,
    fixed_rate_term_years: int | None = None,
    refi_interest_rate: float | None = None,
) -> list[AnlageVYear]:
    """rent_growth_rates: one year-over-year growth factor per year (e.g.
    1.025 = +2.5% that year) applied cumulatively to annual_rental_income,
    starting from year 2 (year 1 uses the base amount as-is). None/shorter
    than `years` = no growth for the missing years (flat, the old
    behaviour).

    fixed_rate_term_years + refi_interest_rate: if both given and
    fixed_rate_term_years < years, the loan is refinanced at that point —
    a brand new annuity starts on the remaining balance, at
    refi_interest_rate, same tilgung_rate. Otherwise interest_rate applies
    for the whole horizon (the old behaviour)."""
    afa_rate = AFA_RATE_PRE_1925 if year_built and year_built < 1925 else AFA_RATE_POST_1924
    depreciable_base = purchase_price * (1 - LAND_VALUE_RATIO)
    afa = depreciable_base * afa_rate

    tax_rate = marginal_tax_rate(annual_gross_household_income, splitting=splitting)

    refinances = fixed_rate_term_years is not None and refi_interest_rate is not None and fixed_rate_term_years < years
    balance_at_refi = _remaining_balance(loan_amount, tilgung_rate, interest_rate, fixed_rate_term_years * 12) if refinances else None

    rows = []
    cumulative_rent = annual_rental_income
    for year in range(1, years + 1):
        if year > 1:
            growth = rent_growth_rates[year - 2] if rent_growth_rates and year - 2 < len(rent_growth_rates) else 1.0
            cumulative_rent *= growth

        if refinances and year > fixed_rate_term_years:
            months_since_refi = (year - fixed_rate_term_years) * 12
            balance_start = _remaining_balance(balance_at_refi, tilgung_rate, refi_interest_rate, months_since_refi - 12)
            rate_this_year = refi_interest_rate
        else:
            balance_start = _remaining_balance(loan_amount, tilgung_rate, interest_rate, (year - 1) * 12)
            rate_this_year = interest_rate

        # Interest = opening balance × the year's rate — same annual
        # approximation as core.deal_analysis.calculate_afa_year1's sibling,
        # mortgage_interest_year1 (loan_amount × interest_rate). Deriving it
        # instead as "fixed scheduled payment − principal paid" breaks once
        # the loan is paid off partway through a year (the small true final
        # payment gets replaced by a full year's payment, wrongly inflating
        # this year's "interest" back up) — this formula has no such edge case.
        mortgage_interest = balance_start * rate_this_year

        taxable_result = (
            cumulative_rent - afa - mortgage_interest - hausgeld_net_annual - insurance_annual
        )
        rows.append(
            AnlageVYear(
                year=year,
                rental_income=cumulative_rent,
                afa=afa,
                mortgage_interest=mortgage_interest,
                hausgeld=hausgeld_net_annual,
                insurance=insurance_annual,
                taxable_result=taxable_result,
                tax_impact=taxable_result * tax_rate,
            )
        )
    return rows
