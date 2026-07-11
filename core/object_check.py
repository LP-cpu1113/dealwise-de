"""Step 2 — Object Check.

Compares a scraped/manual listing against the user's Step 1 buying power,
and estimates German purchase-side transaction costs.
"""

from __future__ import annotations

from config.settings import (
    ASSUMED_GROSS_YIELD,
    AVG_RENT_PER_SQM_BY_BUNDESLAND,
    BORDERLINE_OVERAGE_FRACTION,
    GRUNDBUCH_RATE,
    GRUNDERWERBSTEUER_RATES,
    MAKLER_RATE,
    NOTARY_RATE,
)
from core.models import (
    BuyingPowerResult,
    ListingData,
    ObjectCheckResult,
    PurchaseCosts,
)


def check_object(listing: ListingData, buying_power: BuyingPowerResult) -> ObjectCheckResult:
    """Main entry point for Step 2.

    Pipeline:
      1. Estimate purchase costs (Grunderwerbsteuer + notary + Makler).
      2. Compare listing price (+ costs) against the user's safe range.
      3. Classify as "possible" / "borderline" / "too_expensive".
    """
    if listing.purchase_price is None:
        raise ValueError("This listing has no purchase price — please fill it in manually.")

    purchase_costs = estimate_purchase_costs(listing.purchase_price, listing.bundesland, listing.is_provisionsfrei)
    total_cost = listing.purchase_price + purchase_costs.total_purchase_costs
    verdict = classify_affordability(total_cost, buying_power)

    return ObjectCheckResult(listing=listing, purchase_costs=purchase_costs, verdict=verdict)


def estimate_purchase_costs(
    purchase_price: float, bundesland: str | None, is_provisionsfrei: bool | None = None
) -> PurchaseCosts:
    """Grunderwerbsteuer (state-dependent, see settings.GRUNDERWERBSTEUER_RATES)
    + notary costs (settings.NOTARY_RATE) + land registry entry
    (settings.GRUNDBUCH_RATE — a separate fee from the notary's own, for
    registering the ownership transfer in the Grundbuch) + Makler costs
    (settings.MAKLER_RATE, skipped when the listing is confirmed
    "provisionsfrei" — real example found a listing where this default
    would have overstated total purchase costs by ~6.400€).

    Falls back to the national-average Grunderwerbsteuer rate when the
    listing's Bundesland isn't known (most scraped listings only give a city
    / postal code, not the state).
    """
    rate = GRUNDERWERBSTEUER_RATES.get(bundesland or "default", GRUNDERWERBSTEUER_RATES["default"])

    grunderwerbsteuer = purchase_price * rate
    notary_costs = purchase_price * NOTARY_RATE
    grundbuch_costs = purchase_price * GRUNDBUCH_RATE
    makler_costs = 0.0 if is_provisionsfrei else purchase_price * MAKLER_RATE

    return PurchaseCosts(
        grunderwerbsteuer=grunderwerbsteuer,
        notary_costs=notary_costs,
        grundbuch_costs=grundbuch_costs,
        makler_costs=makler_costs,
        total_purchase_costs=grunderwerbsteuer + notary_costs + grundbuch_costs + makler_costs,
    )


def classify_affordability(total_cost: float, buying_power: BuyingPowerResult) -> str:
    """Returns "possible" | "borderline" | "too_expensive" based on where
    total_cost falls relative to max_safe_price, with a
    BORDERLINE_OVERAGE_FRACTION cushion above it before calling it
    outright too expensive."""
    if total_cost <= buying_power.max_safe_price:
        return "possible"
    if total_cost <= buying_power.max_safe_price * (1 + BORDERLINE_OVERAGE_FRACTION):
        return "borderline"
    return "too_expensive"


def estimate_market_rent(listing: ListingData) -> float | None:
    """Uses the listing's stated rent if present. Otherwise estimates from
    living area x Bundesland average rent/m² (settings.AVG_RENT_PER_SQM_BY_BUNDESLAND)
    — independent of purchase price, unlike a yield-of-price shortcut.

    This is a state-level average — a rough regional benchmark, not a
    district-level valuation. Real rents vary a lot within a state (and within
    a city). Always prefer a real comp: the user can enter an actual rent in
    the manual entry form to override this estimate.
    """
    if listing.listed_rent:
        return listing.listed_rent
    if listing.living_area_sqm:
        rent_per_sqm = AVG_RENT_PER_SQM_BY_BUNDESLAND.get(
            listing.bundesland or "default", AVG_RENT_PER_SQM_BY_BUNDESLAND["default"]
        )
        return listing.living_area_sqm * rent_per_sqm
    if listing.purchase_price:
        return listing.purchase_price * ASSUMED_GROSS_YIELD / 12
    return None
