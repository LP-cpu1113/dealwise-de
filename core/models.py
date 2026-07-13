"""Shared data models passed between Buying Power -> Object Check -> Deal Analysis.

Using pydantic so every downstream module (core, scraping, llm, pages) works
against one typed contract instead of loose dicts in st.session_state.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


# ── Step 1: Buying Power ───────────────────────────────────────────────────────

class OtherProperty(BaseModel):
    """An already-owned investment property. value/remaining_loan determine
    usable equity via Nachbeleihung; loan_payment is a monthly expense;
    rental_income is extra income (banks only recognize a
    RENTAL_INCOME_BANK_RECOGNITION share of it).

    year_built/interest_rate are optional and only used for Step 5's
    combined-portfolio Anlage V view (real AfA + real mortgage-interest
    deduction for this property, via the same project_anlage_v() the
    analyzed listing uses) — Step 1's own affordability math never needed
    them. Left None, the combined view falls back to loan_payment treated
    as pure interest (a conservative, slightly-off proxy) and no AfA for
    this property specifically."""
    value: float = 0.0
    remaining_loan: float = 0.0
    loan_payment: float = 0.0
    rental_income: float = 0.0
    year_built: int | None = None
    interest_rate: float | None = None
    # Full Hausgeld (not the landlord's net share — see
    # HAUSGELD_LANDLORD_SHARE, applied where this is used) and the
    # building insurance premium, both direct-entry like the analyzed
    # listing's own listing.hausgeld — no area_sqm collected for other
    # properties, so no per-sqm fallback estimate is possible here; left
    # None, the combined view treats both as 0 (no deduction), not a
    # guessed assumption.
    hausgeld_monthly: float | None = None
    insurance_annual: float | None = None


class BuyingPowerInputs(BaseModel):
    net_monthly_salary: float
    partner_net_salary: float | None = None
    existing_loan_payments: float = 0.0        # car loan/leasing, consumer loans (Verbraucherkredit), personal/student loans, child maintenance/alimony — real committed obligations, not general living costs
    current_rent: float = 0.0                   # what you pay in rent now, if you rent — not debt, but reduces disposable income until you buy
    available_savings: float = 0.0

    other_properties: list[OtherProperty] = Field(default_factory=list)  # zero or more — some buyers own several

    fixed_rate_term_years: int = 10       # 10 / 15 / 20 / 25 / 30
    tilgung_rate: float = 0.02            # continuous, e.g. 2.2% — see pages/1_Buying_Power.py


class BuyingPowerResult(BaseModel):
    bank_likely_limit: float           # the loan itself — the headline number
    max_safe_price: float               # loan + total usable equity
    recommended_search_min: float
    recommended_search_max: float

    # Secondary, smaller-displayed numbers — see pages/1_Buying_Power.py.
    monthly_payment_for_max_loan: float     # what you'd actually pay/month for bank_likely_limit, computed forward from it
    total_monthly_expenses: float           # auto-summed: existing loans + other expenses + other property's loan payment
    remaining_balance_at_refinancing: float  # loan balance left when the fixed-rate term ends (Anschlussfinanzierung)

    # Carried forward from BuyingPowerInputs so Step 3 (Deal Analysis) can
    # reuse the same mortgage assumptions without re-reading Step 1's form.
    total_available_equity: float
    tilgung_rate: float
    fixed_rate_term_years: int

    # Carried forward so Step 5 (Tax Impact) can optionally show a combined
    # portfolio Anlage V view (rental income + loan interest from properties
    # already owned, not just the one being analyzed) alongside the default
    # single-property view — real German Anlage V tax combines all rental
    # objects, but until this was added, other_properties was collected in
    # Step 1's form and used for Step 1's own affordability math, then simply
    # discarded (a real gap found manually 2026-07-12).
    other_properties: list[OtherProperty] = Field(default_factory=list)


# ── Step 2: Object Check ───────────────────────────────────────────────────────

class ListingData(BaseModel):
    source_url: str
    source_site: str                       # "immowelt.de" | "immobilienscout24.de"
    purchase_price: float | None = None
    living_area_sqm: float | None = None
    rooms: float | None = None
    year_built: int | None = None
    last_renovated_year: int | None = None    # a well-renovated older building can rent/sell like a much newer one
    energy_class: str | None = None
    location: str | None = None
    plz: str | None = None  # postal code — used to compute a real distance_from_center_km at rent-prediction time (see phase2/rent_model/geo_distance.py), not just as a display field
    bundesland: str | None = None
    listed_rent: float | None = None
    hausgeld: float | None = None

    # #viewad-details (Wohnfläche, Zimmer, Schlafzimmer, Badezimmer, Etage,
    # Wohnungstyp, Baujahr, Hausgeld, Provision) has no structured field for
    # these amenities — best-effort keyword search over the free-text
    # description for a KAUFEN target listing instead (see
    # scraping/parser.py) — None means "not mentioned", not "confirmed
    # absent". Kleinanzeigen RENTAL listings (the rent model's training
    # source) DO have a separate structured checkbox block for these
    # (#viewad-configuration — see scraping/rent_comps.py's
    # fetch_detailed_comps, found 2026-07-12), just not this app's own
    # KAUFEN scraper for the property actually being evaluated.
    has_fitted_kitchen: bool | None = None   # Einbauküche — worth ~50-120€/month in rent (praxiswissen-immobilien.de)
    has_balcony: bool | None = None           # Balkon/Terrasse — worth ~50-90€/month in rent
    has_elevator: bool | None = None          # Aufzug/Fahrstuhl
    has_garden: bool | None = None            # Garten/-mitnutzung — added to the rent model's _FEATURES 2026-07-13, backtested real gain (MAE 3.4380->3.4025 combined with the other three new booleans, full 5015-row dataset)
    has_parking: bool | None = None           # Garage/Stellplatz — same backtest as has_garden
    has_recent_renovation: bool | None = None  # keyword "renoviert/saniert/kernsaniert" — same backtest as has_garden
    is_provisionsfrei: bool | None = None     # no buyer-side Makler fee — real example found a listing with a "keine Provision, courtagefrei" field where our default MAKLER_RATE would have overstated purchase costs by ~6.400€

    was_manually_entered: bool = False


class PurchaseCosts(BaseModel):
    grunderwerbsteuer: float
    notary_costs: float
    grundbuch_costs: float     # land registry entry (Grundbucheintragung) — separate from the notary's own fee
    makler_costs: float
    total_purchase_costs: float


class ObjectCheckResult(BaseModel):
    listing: ListingData
    purchase_costs: PurchaseCosts
    verdict: str                             # "possible" | "borderline" | "too_expensive"


# ── Step 3: Deal Analysis ──────────────────────────────────────────────────────

class InvestmentScoreBreakdown(BaseModel):
    cash_flow_score: float
    financing_score: float
    tax_efficiency_score: float
    risk_score: float
    deal_quality_score: float
    total_score: float


class DealAnalysisResult(BaseModel):
    investment_score: InvestmentScoreBreakdown
    bankability_ltv_tier: int              # 80 / 90 / 100 / 110
    monthly_cash_flow: float
    tax_estimate_year1: float
    equity_after_10_years: float
    break_even_rent: float
    refinancing_risk: str                  # "low" | "medium" | "high"

    # Carried forward so Phase 2's tax_module can run a multi-year Anlage V
    # projection without re-deriving the loan/rate/rent this step already
    # computed from the listing + buying power inputs.
    loan_amount: float
    interest_rate: float
    monthly_rent: float

    # Sub-components of the metrics above, carried forward purely so
    # pages/3_Deal_Analysis.py can show how each number is built up instead
    # of presenting it as a black box (see monthly_cash_flow, tax_estimate_year1,
    # break_even_rent — all derived from these same building blocks).
    monthly_mortgage_payment: float
    hausgeld_monthly: float             # full fee paid to the Hausverwaltung
    hausgeld_net_monthly: float         # landlord's real cost after tenant Nebenkosten reimbursement — see HAUSGELD_LANDLORD_SHARE
    insurance_monthly: float
    afa_year1: float
    mortgage_interest_year1: float
