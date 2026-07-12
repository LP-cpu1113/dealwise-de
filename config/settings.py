import os
from dotenv import load_dotenv

load_dotenv()

# ── API keys ──────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY: str = os.environ["ANTHROPIC_API_KEY"]
APIFY_API_TOKEN: str = os.getenv("APIFY_API_TOKEN", "")

CLAUDE_MODEL: str = os.getenv("CLAUDE_MODEL", "claude-opus-4-8")

# ── Bank calculation constants ────────────────────────────────────────────────
MAX_LOAN_MULTIPLIER = 110          # max loan = 110x net monthly income
AFFORDABILITY_RATIO = 0.35         # monthly payment ≤ 35% of net income
RENTAL_INCOME_BANK_RECOGNITION = 0.80  # banks count 80% of gross rent
NACHBELEIHUNG_LTV_CAP = 0.80        # banks let you tap equity up to 80% LTV on an already-owned property
BORDERLINE_OVERAGE_FRACTION = 0.10  # up to 10% over max_safe_price still counts as "borderline", not "too_expensive"

# ── Purchase cost rates (Germany) ────────────────────────────────────────────
GRUNDERWERBSTEUER_RATES: dict[str, float] = {
    "Bayern": 0.035,
    "Berlin": 0.06,
    "Brandenburg": 0.065,
    "Baden-Württemberg": 0.05,
    "Bremen": 0.05,
    "Hamburg": 0.055,
    "Hessen": 0.06,
    "Mecklenburg-Vorpommern": 0.06,
    "Niedersachsen": 0.05,
    "NRW": 0.065,
    "Rheinland-Pfalz": 0.05,
    "Saarland": 0.065,
    "Sachsen": 0.035,
    "Sachsen-Anhalt": 0.05,
    "Schleswig-Holstein": 0.065,
    "Thüringen": 0.065,
    "default": 0.055,
}
# Notary + Grundbuch combined are widely quoted as ~1.5% (Check24: a real
# 300k EUR example breaks down to Notarkosten 3,023 EUR / 1.01% and
# Grundbuchkosten 1,588 EUR / 0.53%, summing to ~1.5%) — split into the two
# real components below instead of lumping both under "Notary".
NOTARY_RATE = 0.01         # ~1.0% of purchase price — the notary's own fee alone
GRUNDBUCH_RATE = 0.005     # ~0.5% of purchase price — land registry entry (Grundbucheintragung), separate from the notary's own fee
MAKLER_RATE = 0.0357       # 3.57% incl. VAT (buyer share, where applicable)

# ── Mortgage assumptions ──────────────────────────────────────────────────────
# Effective annual rate by fixed-rate term and LTV tier (Beleihungsauslauf).
# The 80% column is a real, verbatim-verified market rate: Finanztip.de,
# 2026-07-01 (see phase2/mortgage_rates for the Bundesbank long-run series).
# The 90/100/110 columns are NOT directly quoted from one table — they're the
# 80% rate plus a premium picked from the middle of the surcharge ranges
# reported across multiple market sources (Interhyp, general Bauzinsen
# coverage): +0.1-0.3pp for 90%, +0.3-0.8pp for 100%, +0.8-1.5pp for a
# 110% (Kaufpreis + Nebenkosten) loan. Revisit with a single-source table if
# more precision is needed.
ASSUMED_INTEREST_RATES: dict[int, dict[int, float]] = {
    10: {80: 0.038, 90: 0.040, 100: 0.043, 110: 0.047},
    15: {80: 0.041, 90: 0.043, 100: 0.046, 110: 0.050},
    20: {80: 0.043, 90: 0.045, 100: 0.048, 110: 0.052},
    25: {80: 0.044, 90: 0.046, 100: 0.049, 110: 0.053},
    30: {80: 0.045, 90: 0.047, 100: 0.050, 110: 0.054},
}
SEARCH_RANGE_LOWER_FRACTION = 0.85  # recommended search range = [85% of max safe price, max safe price]

# ── Rent / valuation assumptions ──────────────────────────────────────────────
# Average asking rent (Kaltmiete) per m², by Bundesland — Q1 2026, Engel & Völkers.
# Used to estimate market rent from a listing's living area + location when the
# listing itself states no rent (the common case for "kaufen" listings). This
# is independent of the purchase price, unlike a yield-of-price shortcut, so it
# also works as an honest reference value for the deal-quality score.
AVG_RENT_PER_SQM_BY_BUNDESLAND: dict[str, float] = {
    "Hamburg": 17.87,
    "Berlin": 17.86,
    "Baden-Württemberg": 12.63,
    "Schleswig-Holstein": 12.16,
    "Bremen": 11.88,
    "Hessen": 11.42,
    "Bayern": 11.23,
    "Rheinland-Pfalz": 11.23,
    "Brandenburg": 10.79,
    "NRW": 10.54,
    "Niedersachsen": 9.79,
    "Saarland": 9.55,
    "Mecklenburg-Vorpommern": 9.27,
    "Thüringen": 8.25,
    "Sachsen": 8.00,
    "Sachsen-Anhalt": 7.54,
    "default": 12.78,  # national average
}
ASSUMED_GROSS_YIELD = 0.04  # last-resort rent fallback when living area is also unknown

# Berlin Neubau (newest completions) asking rent — IBB (Investitionsbank
# Berlin, the state development bank)'s Wohnungsmarktbericht 2025, verbatim:
# "für neue Gebäude (ab 2024) ermittelte die IBB einen leichten Rückgang -
# von 20,50 Euro auf 19,97 Euro pro Quadratmeter". Used as a per-era
# calibration anchor for phase2/rent_model/model.py's Berlin+Neubau cell,
# which only has ~6 real training rows — too thin to trust a
# self-calibrated ratio for (see _compute_calibration_ratios), so this
# sourced, official figure is used instead of extrapolating from that
# small sample. Real official Angebotsmiete (current asking rent), not a
# Mietspiegel-style blend across existing tenancy ages.
BERLIN_NEUBAU_RENT_PER_SQM = 19.97

# Kaltmiete sanity-check range by city + room count — deliberately NOT
# presented as an "observed min/max" statistic from any specific listing
# count. User's own framing (2026-07-09), after proposing then explicitly
# walking back a claim of measuring the Berlin row from ~1,210 live
# ImmoScout24 Neubau listings: "geriau pažymėti jas kaip 'practical market
# range', o ne 'observed min/max'" (better to label these as a practical
# market range, not an observed min/max) — a rough, practitioner judgment
# range per room count, for plausibility-checking a prediction, not a
# measured statistic, and not a hard rule to clip predictions to. Excludes
# WG rooms, WBS housing, furnished/serviced/temporary lets, and obvious
# luxury outliers by design (same categories excluded from
# phase2/rent_model's own training data).
#
# Only Berlin is actually wired into Deal Suggestions today (see
# pages/7_Deal_Suggestions.py's city_slug selectbox) — the other 49 cities
# are here ready for when that page supports more than one city, not
# actively used yet. Keys are lowercase city names matching how a future
# city_slug would be formed (spaces/umlauts kept as-is, not slugified,
# since this is a lookup dict, not a URL fragment).
PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS: dict[str, dict[int, tuple[float, float]]] = {
    "münchen": {1: (700, 1800), 2: (1000, 2800), 3: (1500, 4000), 4: (2000, 5500)},
    "frankfurt am main": {1: (600, 1600), 2: (850, 2400), 3: (1200, 3500), 4: (1600, 4500)},
    "freiburg": {1: (550, 1500), 2: (800, 2200), 3: (1100, 3000), 4: (1500, 4000)},
    "stuttgart": {1: (550, 1500), 2: (800, 2200), 3: (1100, 3000), 4: (1500, 4000)},
    "berlin": {1: (450, 1500), 2: (600, 2200), 3: (800, 3000), 4: (1000, 4000)},
    "hamburg": {1: (500, 1500), 2: (700, 2200), 3: (950, 3000), 4: (1300, 4000)},
    "düsseldorf": {1: (500, 1400), 2: (700, 2000), 3: (950, 2800), 4: (1200, 3800)},
    "köln": {1: (500, 1400), 2: (700, 2000), 3: (950, 2800), 4: (1200, 3800)},
    "heidelberg": {1: (500, 1400), 2: (700, 2000), 3: (950, 2700), 4: (1200, 3500)},
    "mainz": {1: (450, 1300), 2: (650, 1900), 3: (900, 2600), 4: (1100, 3400)},
    "wiesbaden": {1: (450, 1300), 2: (650, 1900), 3: (900, 2600), 4: (1100, 3400)},
    "bonn": {1: (450, 1300), 2: (650, 1900), 3: (850, 2500), 4: (1100, 3300)},
    "münster": {1: (450, 1300), 2: (650, 1900), 3: (850, 2500), 4: (1100, 3300)},
    "potsdam": {1: (450, 1300), 2: (650, 1900), 3: (850, 2500), 4: (1100, 3300)},
    "regensburg": {1: (450, 1250), 2: (650, 1850), 3: (850, 2400), 4: (1100, 3200)},
    "augsburg": {1: (450, 1250), 2: (650, 1800), 3: (850, 2400), 4: (1100, 3200)},
    "nürnberg": {1: (400, 1200), 2: (600, 1700), 3: (800, 2300), 4: (1000, 3000)},
    "karlsruhe": {1: (450, 1250), 2: (650, 1800), 3: (850, 2400), 4: (1100, 3200)},
    "mannheim": {1: (400, 1200), 2: (600, 1700), 3: (800, 2300), 4: (1000, 3000)},
    "darmstadt": {1: (450, 1300), 2: (650, 1900), 3: (900, 2600), 4: (1100, 3400)},
    "hannover": {1: (400, 1200), 2: (550, 1700), 3: (750, 2300), 4: (950, 3000)},
    "bremen": {1: (350, 1100), 2: (500, 1600), 3: (700, 2200), 4: (900, 2800)},
    "leipzig": {1: (350, 1100), 2: (500, 1500), 3: (650, 2000), 4: (850, 2600)},
    "dresden": {1: (350, 1100), 2: (500, 1500), 3: (650, 2000), 4: (850, 2600)},
    "dortmund": {1: (350, 1000), 2: (500, 1500), 3: (650, 2000), 4: (850, 2500)},
    "essen": {1: (350, 1000), 2: (500, 1500), 3: (650, 2000), 4: (850, 2500)},
    "bochum": {1: (350, 1000), 2: (500, 1400), 3: (650, 1900), 4: (800, 2400)},
    "wuppertal": {1: (300, 900), 2: (450, 1300), 3: (600, 1800), 4: (750, 2300)},
    "bielefeld": {1: (350, 1000), 2: (500, 1400), 3: (650, 1900), 4: (800, 2400)},
    "kiel": {1: (400, 1100), 2: (550, 1600), 3: (750, 2100), 4: (950, 2800)},
    "lübeck": {1: (400, 1100), 2: (550, 1600), 3: (750, 2100), 4: (950, 2800)},
    "rostock": {1: (400, 1100), 2: (550, 1600), 3: (750, 2100), 4: (950, 2800)},
    "aachen": {1: (400, 1100), 2: (550, 1600), 3: (750, 2100), 4: (950, 2800)},
    "braunschweig": {1: (350, 1000), 2: (500, 1500), 3: (700, 2000), 4: (900, 2600)},
    "osnabrück": {1: (350, 1000), 2: (500, 1500), 3: (700, 2000), 4: (900, 2600)},
    "oldenburg": {1: (350, 1000), 2: (500, 1500), 3: (700, 2000), 4: (900, 2600)},
    "göttingen": {1: (350, 1000), 2: (500, 1500), 3: (700, 2000), 4: (900, 2600)},
    "paderborn": {1: (350, 1000), 2: (500, 1400), 3: (650, 1900), 4: (850, 2500)},
    "kassel": {1: (350, 1000), 2: (500, 1400), 3: (650, 1900), 4: (850, 2500)},
    "saarbrücken": {1: (350, 1000), 2: (500, 1400), 3: (650, 1900), 4: (850, 2500)},
    "erfurt": {1: (350, 1000), 2: (500, 1400), 3: (650, 1900), 4: (850, 2500)},
    "halle (saale)": {1: (300, 900), 2: (450, 1300), 3: (600, 1800), 4: (750, 2300)},
    "magdeburg": {1: (300, 900), 2: (400, 1200), 3: (550, 1600), 4: (700, 2000)},
    "chemnitz": {1: (250, 800), 2: (350, 1100), 3: (500, 1500), 4: (650, 1900)},
    "duisburg": {1: (300, 900), 2: (450, 1300), 3: (600, 1800), 4: (750, 2300)},
    "gelsenkirchen": {1: (250, 800), 2: (400, 1200), 3: (550, 1600), 4: (700, 2000)},
    "mönchengladbach": {1: (300, 900), 2: (450, 1300), 3: (600, 1800), 4: (750, 2300)},
    "krefeld": {1: (300, 900), 2: (450, 1300), 3: (600, 1800), 4: (750, 2300)},
    "oberhausen": {1: (250, 800), 2: (400, 1200), 3: (550, 1600), 4: (700, 2000)},
    "hagen": {1: (250, 800), 2: (400, 1200), 3: (550, 1600), 4: (700, 2000)},
}

# ── Running cost assumptions (simplified per-sqm rules of thumb) ─────────────
ASSUMED_INSURANCE_ANNUAL_PER_SQM = 4.0      # Wohngebäudeversicherung (building only, not tenant Hausrat), €/m²/year — research/building_insurance_cost.md
ASSUMED_HAUSGELD_MONTHLY_PER_SQM = 3.0      # fallback only, when a listing doesn't state Hausgeld

# A stated Hausgeld this many times above ASSUMED_HAUSGELD_MONTHLY_PER_SQM is
# flagged on Object Check (see pages/2_Object_Check.py) as a risk signal, not
# just silently netted into cash flow via HAUSGELD_LANDLORD_SHARE below — the
# landlord-share math already prices in the recurring cost, but not the reason
# a WEG might be charging well above typical (e.g. a larger Instandhaltungsrücklage
# saved up in anticipation of a mandatory heating system replacement in an
# older, poor-energy-class building — real example: a 1964 Berlin listing,
# Energieklasse E, oil heating, Hausgeld 7.85€/m² vs. the 3.0€/m² assumption).
HAUSGELD_HIGH_WARNING_MULTIPLIER = 1.5
POOR_ENERGY_CLASSES = frozenset({"D", "E", "F", "G", "H"})

# Rent in this app is Kaltmiete (see AVG_RENT_PER_SQM_BY_BUNDESLAND below) — the
# tenant pays Hausgeld's Betriebskosten share back separately via Nebenkosten,
# so only this non-recoverable share (Instandhaltungsrücklage + Verwaltungskosten)
# is the landlord's real net cost. No separate "maintenance" line: Instandhaltungsrücklage
# is already part of Hausgeld, not an addition to it. See research/hausgeld_tenant_landlord_split.md
# — soft rule-of-thumb (~17-23%), not a fixed legal ratio.
HAUSGELD_LANDLORD_SHARE = 0.20

# ── Investment score weights ──────────────────────────────────────────────────
SCORE_WEIGHTS: dict[str, float] = {
    "cash_flow": 0.30,
    "financing": 0.25,
    "tax_efficiency": 0.20,
    "risk": 0.15,
    "deal_quality": 0.10,
}

# ── Investment score tuning constants (kept here, not hardcoded, so the
# "fully visible to the user" scoring formulas stay inspectable) ─────────────
CASH_FLOW_SCORE_EUR_PER_POINT = 10.0        # each €10/month of cash flow = 1 point, from a neutral 50
FINANCING_SCORE_LTV_BASE = 80               # LTV tier at/below this scores 100
FINANCING_SCORE_PER_LTV_POINT = 2.5         # points lost per 1% of LTV above the base
TAX_EFFICIENCY_SCORE_EUR_PER_POINT = 50.0   # each €50 of year-1 deductible loss/profit = 1 point, from a neutral 50
DEAL_QUALITY_SCORE_PER_RATIO_POINT = 200.0  # each 1% listing price is above/below estimated value = 2 points, from a neutral 50
REFINANCING_RISK_SCORE: dict[str, float] = {"low": 0.2, "medium": 0.5, "high": 0.9}
REFINANCING_NEGLIGIBLE_BALANCE_EUR = 15000.0  # a lump sum plausibly paid off in cash instead of refinanced — an assumption, not a sourced figure

# ── AfA (depreciation) ───────────────────────────────────────────────────────
AFA_RATE_POST_1924 = 0.02    # 2% per year for buildings built after 1924
AFA_RATE_PRE_1925 = 0.025   # 2.5% per year for pre-1925 buildings
LAND_VALUE_RATIO = 0.20      # assume 20% of purchase price is land (not depreciable)

# Rent growth assumption for Tax Module — Staffelmiete contracts typically
# run 3-5%/year, but real Berlin Mietspiegel history (2003-2026) averages
# only 2.63%/year (see research/rent_history_research.md); 3% sits close to
# both. See research/rent_increase_mechanics.md for the Staffelmiete range.
STAFFELMIETE_TYPICAL_ANNUAL_GROWTH = 0.03

# ── Listing sources ───────────────────────────────────────────────────────────
# Immowelt (DataDome) and ImmoScout24 (AWS WAF) both block automated access to
# their listing detail pages — confirmed by direct testing, not assumption.
# AGB-checked directly for all three (no scraping/bot/crawler prohibition
# found) — see research/german_real_estate_platforms_scraping.md. The other
# three below have an explicit AGB ban (ImmoScout24, Kalaydo/markt.de) or
# active bot protection in practice (Immowelt: DataDome) and stay manual-only.
SUPPORTED_SOURCES = ["kleinanzeigen.de", "immobilien.de", "quoka.de"]
MANUAL_ONLY_SOURCES = ["immowelt.de", "immobilienscout24.de", "immonet.de", "markt.de"]
