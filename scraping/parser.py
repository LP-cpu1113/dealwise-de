"""Shared normalization helpers for raw scraped/API fields.

Both playwright_scraper.py and apify_fallback.py return heterogeneous raw
dicts (different key names, German number formats, unit strings). This
module converts them into the clean ListingData model.
"""

from __future__ import annotations

import re

from core.models import ListingData

_NUMBER_RE = re.compile(r"[\d.,]+")
_ENERGY_CLASS_RE = re.compile(r"Energieeffizienzklasse:?\s*([A-H]\+{0,2})", re.IGNORECASE)


def parse_price(raw: str | float | None) -> float | None:
    """Handles German number formats, e.g. "450.000 €" -> 450000.0.

    Returns None for non-numeric placeholders like "VB" or "Preis auf Anfrage".
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)

    match = _NUMBER_RE.search(raw)
    if not match:
        return None

    number = match.group(0).replace(".", "").replace(",", ".")
    try:
        return float(number)
    except ValueError:
        return None


def parse_area(raw: str | float | None) -> float | None:
    """Handles strings like "78,5 m²" -> 78.5."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)

    match = _NUMBER_RE.search(raw)
    if not match:
        return None

    number = match.group(0).replace(".", "").replace(",", ".")
    try:
        return float(number)
    except ValueError:
        return None


def parse_energy_class(description_text: str | None) -> str | None:
    """Extracts e.g. "D" from free-text like "Energieeffizienzklasse: D",
    which is where Kleinanzeigen listings mention it (no structured field)."""
    if not description_text:
        return None
    match = _ENERGY_CLASS_RE.search(description_text)
    return match.group(1).upper() if match else None


def to_listing_data(raw: dict, source_url: str, source_site: str) -> ListingData:
    """Assembles a ListingData from a normalized raw field dict.

    Expected raw keys: title, price, locality, details (dict of German
    labels -> value strings, e.g. {"Wohnfläche": "72 m²", "Baujahr": "1895"}),
    description.
    """
    details = raw.get("details", {})

    return ListingData(
        source_url=source_url,
        source_site=source_site,
        purchase_price=parse_price(raw.get("price")),
        living_area_sqm=parse_area(details.get("Wohnfläche")),
        rooms=parse_area(details.get("Zimmer")),
        year_built=int(m.group(0)) if (m := re.search(r"\d{4}", details.get("Baujahr", ""))) else None,
        energy_class=parse_energy_class(raw.get("description")),
        location=raw.get("locality"),
        listed_rent=None,
        hausgeld=parse_price(details.get("Hausgeld")),
        was_manually_entered=False,
    )
