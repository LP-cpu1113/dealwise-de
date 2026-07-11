"""Step 3 — Deal Analysis.

Computes the Investment Score (0-100, fully transparent), bankability tier,
monthly cash flow, year-1 tax estimate, 10-year equity projection, break-even
rent, and refinancing risk indicator.

Score weights and tuning constants live in config/settings.py so the
breakdown shown to the user always matches the numbers actually used.
"""

from __future__ import annotations

from config.settings import (
    AFA_RATE_POST_1924,
    AFA_RATE_PRE_1925,
    ASSUMED_GROSS_YIELD,
    ASSUMED_HAUSGELD_MONTHLY_PER_SQM,
    ASSUMED_INSURANCE_ANNUAL_PER_SQM,
    CASH_FLOW_SCORE_EUR_PER_POINT,
    DEAL_QUALITY_SCORE_PER_RATIO_POINT,
    FINANCING_SCORE_LTV_BASE,
    FINANCING_SCORE_PER_LTV_POINT,
    HAUSGELD_LANDLORD_SHARE,
    LAND_VALUE_RATIO,
    REFINANCING_NEGLIGIBLE_BALANCE_EUR,
    REFINANCING_RISK_SCORE,
    SCORE_WEIGHTS,
    TAX_EFFICIENCY_SCORE_EUR_PER_POINT,
)
from core.models import (
    BuyingPowerResult,
    DealAnalysisResult,
    InvestmentScoreBreakdown,
    ListingData,
    ObjectCheckResult,
)
from core.object_check import estimate_market_rent
from core.rate_calibration import get_calibrated_rate


def analyze_deal(
    listing: ListingData,
    object_check: ObjectCheckResult,
    buying_power: BuyingPowerResult,
    monthly_rent: float | None = None,
) -> DealAnalysisResult:
    """Main entry point for Step 3. Orchestrates every sub-calculation and
    assembles the final DealAnalysisResult.

    Assumes listing.purchase_price is set — check_object() (Step 2) already
    validates this before an ObjectCheckResult can exist.

    `monthly_rent`: pass in a rent estimate from scraping.rent_comps.estimate_rent()
    (real comparable listings, when available) to use instead of the plain
    Bundesland-average/yield fallback in core.object_check.estimate_market_rent().
    """
    purchase_price = listing.purchase_price
    living_area = listing.living_area_sqm or 0.0

    available_equity = max(
        buying_power.total_available_equity - object_check.purchase_costs.total_purchase_costs, 0.0
    )
    loan_amount = max(purchase_price - available_equity, 0.0)
    ltv_tier = calculate_bankability(purchase_price, available_equity)

    interest_rate = get_calibrated_rate(buying_power.fixed_rate_term_years, ltv_tier)
    monthly_mortgage_payment = loan_amount * (buying_power.tilgung_rate + interest_rate) / 12
    mortgage_interest_year1 = loan_amount * interest_rate

    if monthly_rent is None:
        monthly_rent = estimate_market_rent(listing) or 0.0
    # hausgeld_monthly is the full fee paid to the Hausverwaltung. Rent here is
    # Kaltmiete (see AVG_RENT_PER_SQM_BY_BUNDESLAND), so the tenant separately
    # reimburses its Betriebskosten share via Nebenkosten — only the
    # non-recoverable share (Instandhaltungsrücklage + Verwaltungskosten) is a
    # real net cost to the landlord. See research/hausgeld_tenant_landlord_split.md.
    hausgeld_monthly = listing.hausgeld if listing.hausgeld is not None else living_area * ASSUMED_HAUSGELD_MONTHLY_PER_SQM
    hausgeld_net_monthly = hausgeld_monthly * HAUSGELD_LANDLORD_SHARE
    insurance_monthly = living_area * ASSUMED_INSURANCE_ANNUAL_PER_SQM / 12

    monthly_cash_flow = calculate_monthly_cash_flow(
        monthly_rent, monthly_mortgage_payment, hausgeld_net_monthly, insurance_monthly
    )
    afa_year1 = calculate_afa_year1(purchase_price, listing.year_built)
    tax_estimate_year1 = calculate_tax_estimate_year1(
        purchase_price,
        listing.year_built,
        monthly_rent * 12,
        mortgage_interest_year1,
        hausgeld_net_monthly * 12,
        insurance_monthly * 12,
    )
    equity_after_10_years = calculate_equity_after_n_years(
        purchase_price, loan_amount, buying_power.tilgung_rate, interest_rate, years=10
    )
    break_even_rent = calculate_break_even_rent(
        monthly_mortgage_payment, hausgeld_net_monthly, insurance_monthly
    )
    equity_at_fixed_term = calculate_equity_after_n_years(
        purchase_price, loan_amount, buying_power.tilgung_rate, interest_rate,
        years=buying_power.fixed_rate_term_years,
    )
    remaining_balance_at_term = purchase_price - equity_at_fixed_term
    refinancing_risk = calculate_refinancing_risk(buying_power.fixed_rate_term_years, ltv_tier, remaining_balance_at_term)

    vacancy_risk = _clamp(1 - (monthly_rent - break_even_rent) / monthly_rent, 0.0, 1.0) if monthly_rent > 0 else 1.0
    interest_rate_risk = REFINANCING_RISK_SCORE[refinancing_risk]

    annual_rent = monthly_rent * 12
    estimated_market_value = annual_rent / ASSUMED_GROSS_YIELD if annual_rent > 0 else purchase_price

    scores = {
        "cash_flow": score_cash_flow(monthly_cash_flow),
        "financing": score_financing(ltv_tier),
        "tax_efficiency": score_tax_efficiency(tax_estimate_year1),
        "risk": score_risk(vacancy_risk, interest_rate_risk),
        "deal_quality": score_deal_quality(purchase_price, estimated_market_value),
    }

    return DealAnalysisResult(
        investment_score=calculate_investment_score(scores),
        bankability_ltv_tier=ltv_tier,
        monthly_cash_flow=monthly_cash_flow,
        tax_estimate_year1=tax_estimate_year1,
        equity_after_10_years=equity_after_10_years,
        break_even_rent=break_even_rent,
        refinancing_risk=refinancing_risk,
        loan_amount=loan_amount,
        interest_rate=interest_rate,
        monthly_rent=monthly_rent,
        monthly_mortgage_payment=monthly_mortgage_payment,
        hausgeld_monthly=hausgeld_monthly,
        hausgeld_net_monthly=hausgeld_net_monthly,
        insurance_monthly=insurance_monthly,
        afa_year1=afa_year1,
        mortgage_interest_year1=mortgage_interest_year1,
    )


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# ── Investment Score components (each 0-100, weighted via SCORE_WEIGHTS) ──────

def score_cash_flow(monthly_cash_flow: float) -> float:
    """Neutral at 50 (break-even); +/-1 point per CASH_FLOW_SCORE_EUR_PER_POINT
    of monthly cash flow."""
    return _clamp(50 + monthly_cash_flow / CASH_FLOW_SCORE_EUR_PER_POINT, 0.0, 100.0)


def score_financing(ltv_tier: int) -> float:
    """100 at/below the base LTV tier, losing points per tier step above it."""
    return _clamp(100 - (ltv_tier - FINANCING_SCORE_LTV_BASE) * FINANCING_SCORE_PER_LTV_POINT, 0.0, 100.0)


def score_tax_efficiency(tax_estimate_year1: float) -> float:
    """Neutral at 50. A year-1 loss (negative value, i.e. a tax shield) scores
    above 50; a taxable profit scores below 50."""
    return _clamp(50 - tax_estimate_year1 / TAX_EFFICIENCY_SCORE_EUR_PER_POINT, 0.0, 100.0)


def score_risk(vacancy_risk: float, interest_rate_risk: float) -> float:
    """vacancy_risk and interest_rate_risk are both 0-1 fractions; 100 means
    no risk at all, 0 means maximum risk on both fronts."""
    return _clamp(100 * (1 - (vacancy_risk + interest_rate_risk) / 2), 0.0, 100.0)


def score_deal_quality(listing_price: float, estimated_market_value: float) -> float:
    """Neutral at 50 (priced at estimated market value); scores higher when
    the listing is priced below it, lower when priced above it."""
    if estimated_market_value <= 0:
        return 50.0
    price_ratio = listing_price / estimated_market_value
    return _clamp(50 + (1 - price_ratio) * DEAL_QUALITY_SCORE_PER_RATIO_POINT, 0.0, 100.0)


def calculate_investment_score(scores: dict[str, float]) -> InvestmentScoreBreakdown:
    """Applies config.settings.SCORE_WEIGHTS to the five component scores."""
    total = sum(scores[key] * weight for key, weight in SCORE_WEIGHTS.items())
    return InvestmentScoreBreakdown(
        cash_flow_score=scores["cash_flow"],
        financing_score=scores["financing"],
        tax_efficiency_score=scores["tax_efficiency"],
        risk_score=scores["risk"],
        deal_quality_score=scores["deal_quality"],
        total_score=total,
    )


# ── Financing / bankability ────────────────────────────────────────────────────

def ltv_tier_from_ratio(loan_ratio: float) -> int:
    """Maps a loan-to-value ratio to the bank's pricing tier: 80 / 90 / 100 / 110."""
    if loan_ratio <= 0.80:
        return 80
    if loan_ratio <= 0.90:
        return 90
    if loan_ratio <= 1.00:
        return 100
    return 110


def calculate_bankability(purchase_price: float, available_equity: float) -> int:
    """Returns likely LTV tier: 80 / 90 / 100 / 110, based on how much of the
    purchase price is covered by the buyer's own equity."""
    if purchase_price <= 0:
        return 110
    loan_ratio = 1 - available_equity / purchase_price
    return ltv_tier_from_ratio(loan_ratio)


# ── Cash flow, tax, equity, risk ───────────────────────────────────────────────

def calculate_monthly_cash_flow(
    rent: float, mortgage_payment: float, hausgeld_net: float, insurance: float
) -> float:
    """`hausgeld_net`: only the landlord's non-recoverable share of Hausgeld
    (see HAUSGELD_LANDLORD_SHARE) — the tenant-recoverable share is assumed
    already reimbursed via a separately-collected Nebenkosten payment, not
    modeled as its own income line here."""
    return rent - mortgage_payment - hausgeld_net - insurance


def calculate_afa_year1(purchase_price: float, year_built: int | None) -> float:
    """Year-1 AfA (building depreciation): buildings pre-1925 get a higher
    statutory rate (§7 (5) EStG). Land isn't depreciable, hence LAND_VALUE_RATIO
    is stripped out of the depreciable base first."""
    afa_rate = AFA_RATE_PRE_1925 if year_built and year_built < 1925 else AFA_RATE_POST_1924
    depreciable_base = purchase_price * (1 - LAND_VALUE_RATIO)
    return depreciable_base * afa_rate


def calculate_tax_estimate_year1(
    purchase_price: float,
    year_built: int | None,
    annual_rental_income: float,
    mortgage_interest_year1: float,
    hausgeld_net_annual: float,
    insurance_annual: float,
) -> float:
    """AfA (building depreciation) + mortgage interest + Hausgeld's net,
    non-recoverable share + insurance are deducted from annual rental income.
    Negative result = a tax loss (tax shield); positive = taxable profit.

    `hausgeld_net_annual` excludes the tenant-recoverable share (see
    HAUSGELD_LANDLORD_SHARE) — the recoverable share nets out against the
    Nebenkosten income it's paid from, so neither is modeled explicitly here.
    A simplified estimate — full Phase 2 detail lives in phase2/tax_module."""
    afa_year1 = calculate_afa_year1(purchase_price, year_built)
    total_deductions = afa_year1 + mortgage_interest_year1 + hausgeld_net_annual + insurance_annual
    return annual_rental_income - total_deductions


def calculate_equity_after_n_years(
    purchase_price: float, loan_amount: float, tilgung_rate: float, interest_rate: float, years: int = 10
) -> float:
    """purchase_price - remaining loan balance after `years`, using the
    standard annuity remaining-balance formula. Ignores property value
    appreciation — a deliberately conservative, transparent assumption."""
    if loan_amount <= 0:
        return purchase_price

    monthly_payment = loan_amount * (tilgung_rate + interest_rate) / 12
    monthly_rate = interest_rate / 12
    months = years * 12

    if monthly_rate == 0:
        remaining_balance = max(loan_amount - monthly_payment * months, 0.0)
    else:
        remaining_balance = loan_amount * (1 + monthly_rate) ** months - monthly_payment * (
            ((1 + monthly_rate) ** months - 1) / monthly_rate
        )
        remaining_balance = max(remaining_balance, 0.0)

    return purchase_price - remaining_balance


def calculate_break_even_rent(
    mortgage_payment: float, hausgeld_net: float, insurance: float
) -> float:
    return mortgage_payment + hausgeld_net + insurance


def calculate_refinancing_risk(
    fixed_rate_term_years: int, ltv_tier: int, remaining_balance_at_term: float = float("inf")
) -> str:
    """Returns "low" | "medium" | "high". Shorter fixed-rate terms mean more
    exposure to future rate changes at refinancing; higher LTV means less
    equity cushion — both increase risk.

    remaining_balance_at_term: the actual euro balance left when the fixed
    term ends. A percentage of the original loan doesn't work here — 10%
    of an €800k loan is still €80k, real refinancing exposure, while 10% of
    a small loan might be pocket change. Below REFINANCING_NEGLIGIBLE_BALANCE_EUR
    (an assumption, not a sourced figure — a lump sum a household could
    plausibly just pay off instead of taking out a new mortgage for it),
    LTV stops mattering, so risk is always "low"."""
    if remaining_balance_at_term < REFINANCING_NEGLIGIBLE_BALANCE_EUR:
        return "low"

    risk_points = 0
    if fixed_rate_term_years <= 10:
        risk_points += 2
    elif fixed_rate_term_years <= 15:
        risk_points += 1

    if ltv_tier >= 100:
        risk_points += 2
    elif ltv_tier >= 90:
        risk_points += 1

    if risk_points >= 3:
        return "high"
    if risk_points >= 1:
        return "medium"
    return "low"
