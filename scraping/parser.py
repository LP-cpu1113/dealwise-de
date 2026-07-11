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

# Kleinanzeigen has no structured field for these amenities (confirmed by
# direct inspection of a live listing's #viewad-details — only Wohnfläche,
# Zimmer, Schlafzimmer, Badezimmer, Etage, Wohnungstyp, Baujahr, Hausgeld,
# Provision are structured there). Best-effort keyword search over the
# free-text description instead — a miss means "not mentioned", not
# "confirmed absent", since not every listing spells out every amenity.
_KITCHEN_KEYWORDS = ("einbauküche", "ebk", "küche")  # "küche" alone catches "Neue Küche" etc., real gap found manually
_BALCONY_KEYWORDS = ("balkon", "terrasse")
_ELEVATOR_KEYWORDS = ("aufzug", "fahrstuhl", "lift")
# "Provisionsfrei" is very often right in the title itself (real example:
# "PROVISIONSFREIES HAUPTSTADT-INVESTMENT: ..."), not just the structured
# Maklerprovision/Provision detail field — checked both places. A stated
# percentage/amount ("3,57 % inkl. MwSt.") means a real fee, not "frei".
_PROVISIONSFREI_KEYWORDS = ("provisionsfrei", "keine provision", "courtagefrei", "ohne provision", "ohne makler")
# Matches a renovation year on either side of the keyword: "saniert 2015" /
# "renoviert: 2020" as well as "2018 vollständig saniert" / "2019 im Zuge
# einer Modernisierung" — German phrasing puts the year on both sides about
# equally often, so a one-directional regex would miss half of them.
_HAUSGELD_TEXT_RE = re.compile(r"Hausgeld.{0,60}?([\d.,]+)\s*€", re.IGNORECASE)
_RENOVATION_YEAR_RE = re.compile(
    r"(?:(\d{4})\D{0,20}(?:kernsanier\w*|sanier\w*|renovier\w*|modernisier\w*)"
    r"|(?:kernsanier\w*|sanier\w*|renovier\w*|modernisier\w*)\D{0,20}(\d{4}))",
    re.IGNORECASE,
)


def _mentions_any(description_text: str | None, keywords: tuple[str, ...]) -> bool | None:
    """True if any keyword appears, None if the description is empty/missing
    (unknown) — never False, since absence of the word isn't confirmation
    the feature is actually missing."""
    if not description_text:
        return None
    low = description_text.lower()
    return True if any(kw in low for kw in keywords) else None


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


_NEGATION_WORDS = ("kein", "keine", "keinen", "nicht", "ohne")


def parse_last_renovated_year(description_text: str | None) -> int | None:
    """Extracts a renovation year from free-text like "vollständig saniert
    2018" or "Kernsanierung 2020" — no structured field for this either.
    A well-renovated older building can rent/sell like a much newer one, so
    this matters alongside (not instead of) Baujahr.

    Skips matches like "Baujahr 1905, keine Renovierung bekannt" — a
    negation word between the year and the keyword means there's no real
    renovation to report, not that 1905 was one."""
    if not description_text:
        return None
    match = _RENOVATION_YEAR_RE.search(description_text)
    if not match:
        return None
    span_text = match.group(0).lower()
    if any(neg in span_text for neg in _NEGATION_WORDS):
        return None
    year = int(match.group(1) or match.group(2))
    return year if 1900 <= year <= 2100 else None


def parse_hausgeld_from_text(description_text: str | None) -> float | None:
    """Fallback for when Hausgeld isn't in the structured details table at
    all — real example found it only stated in prose ("Das Hausgeld betrug
    im Abrechnungsjahr 2024 rund 230,70 € pro Monat"), with no "Hausgeld"
    row in the listing's own cost table."""
    if not description_text:
        return None
    match = _HAUSGELD_TEXT_RE.search(description_text)
    return parse_price(match.group(1)) if match else None


def _is_provisionsfrei(title: str | None, description: str | None, details: dict) -> bool | None:
    """True if title/description/the structured Provision(sprovision) field
    says no buyer-side broker fee applies. Checks the title first — real
    example found "provisionsfrei" as effectively the first word of the
    listing's own H1, not buried in prose or only in the details table."""
    provision_field = details.get("Maklerprovision") or details.get("Provision") or ""
    combined = " ".join(filter(None, [title, description, provision_field])).lower()
    if not combined.strip():
        return None
    return True if any(kw in combined for kw in _PROVISIONSFREI_KEYWORDS) else None


def to_listing_data(raw: dict, source_url: str, source_site: str) -> ListingData:
    """Assembles a ListingData from a normalized raw field dict.

    Expected raw keys: title, price, locality, details (dict of German
    labels -> value strings, e.g. {"Wohnfläche": "72 m²", "Baujahr": "1895"}),
    description.
    """
    details = raw.get("details", {})
    description = raw.get("description")
    title = raw.get("title")

    return ListingData(
        source_url=source_url,
        source_site=source_site,
        purchase_price=parse_price(raw.get("price")),
        living_area_sqm=parse_area(details.get("Wohnfläche")),
        rooms=parse_area(details.get("Zimmer")),
        year_built=int(m.group(0)) if (m := re.search(r"\d{4}", details.get("Baujahr", ""))) else None,
        last_renovated_year=parse_last_renovated_year(description),
        energy_class=parse_energy_class(description),
        location=raw.get("locality"),
        listed_rent=None,
        hausgeld=parse_price(details.get("Hausgeld")) or parse_hausgeld_from_text(description),
        has_fitted_kitchen=_mentions_any(description, _KITCHEN_KEYWORDS),
        has_balcony=_mentions_any(description, _BALCONY_KEYWORDS),
        has_elevator=_mentions_any(description, _ELEVATOR_KEYWORDS),
        is_provisionsfrei=_is_provisionsfrei(title, description, details),
        was_manually_entered=False,
    )
