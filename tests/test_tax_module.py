import pytest

from phase2.tax_module.income_tax import income_tax_grundtarif, income_tax_splitting, marginal_tax_rate
from phase2.tax_module.projection import project_anlage_v


def test_income_tax_zero_below_grundfreibetrag():
    assert income_tax_grundtarif(0) == 0.0
    assert income_tax_grundtarif(12348) == 0.0


def test_income_tax_continuous_at_zone_boundaries():
    """The published coefficients should make the tax curve continuous (no
    jump) across each zone boundary, to within rounding of the official
    2-decimal coefficients."""
    assert income_tax_grundtarif(17799) == pytest.approx(income_tax_grundtarif(17800), abs=1.0)
    assert income_tax_grundtarif(69878) == pytest.approx(income_tax_grundtarif(69879), abs=1.0)
    assert income_tax_grundtarif(277825) == pytest.approx(income_tax_grundtarif(277826), abs=100.0)


def test_income_tax_increases_with_income():
    assert income_tax_grundtarif(20000) < income_tax_grundtarif(50000) < income_tax_grundtarif(100000)


def test_marginal_rate_top_zones_are_flat():
    assert marginal_tax_rate(100000) == 0.42
    assert marginal_tax_rate(300000) == 0.45
    assert marginal_tax_rate(5000) == 0.0


def test_splitting_never_costs_more_than_single_assessment():
    """Splitting a combined income across two people is never worse than
    taxing it all under one person's Grundtarif — progressivity means
    spreading income across two brackets can only reduce or match tax."""
    for income in [40000, 80000, 150000, 400000]:
        assert income_tax_splitting(income) <= income_tax_grundtarif(income) + 0.01


def test_project_anlage_v_uses_higher_afa_for_pre_1925():
    old = project_anlage_v(
        purchase_price=200000, year_built=1900, annual_rental_income=12000,
        loan_amount=150000, interest_rate=0.04, tilgung_rate=0.02,
        hausgeld_annual=2000, insurance_annual=200, maintenance_annual=800,
        annual_gross_household_income=60000, years=1,
    )
    new = project_anlage_v(
        purchase_price=200000, year_built=2000, annual_rental_income=12000,
        loan_amount=150000, interest_rate=0.04, tilgung_rate=0.02,
        hausgeld_annual=2000, insurance_annual=200, maintenance_annual=800,
        annual_gross_household_income=60000, years=1,
    )
    assert old[0].afa > new[0].afa


def test_project_anlage_v_interest_declines_as_loan_amortizes():
    rows = project_anlage_v(
        purchase_price=300000, year_built=2000, annual_rental_income=12000,
        loan_amount=250000, interest_rate=0.04, tilgung_rate=0.02,
        hausgeld_annual=2000, insurance_annual=200, maintenance_annual=800,
        annual_gross_household_income=60000, years=5,
    )
    interest_by_year = [r.mortgage_interest for r in rows]
    assert interest_by_year == sorted(interest_by_year, reverse=True)


def test_project_anlage_v_tax_impact_matches_taxable_result_times_rate():
    rows = project_anlage_v(
        purchase_price=200000, year_built=2000, annual_rental_income=12000,
        loan_amount=150000, interest_rate=0.04, tilgung_rate=0.02,
        hausgeld_annual=2000, insurance_annual=200, maintenance_annual=800,
        annual_gross_household_income=60000, years=3,
    )
    rate = marginal_tax_rate(60000)
    for r in rows:
        assert r.tax_impact == pytest.approx(r.taxable_result * rate)
