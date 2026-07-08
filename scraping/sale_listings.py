"""Live search for real, currently-listed FOR-SALE properties on
immobilien.de — the deal-suggestions feature's data source.

Deliberately NOT Kleinanzeigen: this session's rent-comp collection
already leans on Kleinanzeigen and showed soft rate-limiting under
repeated sequential requests, so a second, independent live-query
feature is kept on a different site (see
research/immobilien_de_scraping_findings.md — AGB-checked, no
crawler/bot prohibition found).

Deliberately NOT a stored dataset (unlike phase2/rent_model/data/
training_data.csv): a for-sale listing can be sold within days, so
every call here is a fresh, real-time fetch of what's actually on the
market right now — nothing is cached between calls. One call is ~1
request (the search results page already carries price/area/rooms per
card — no per-listing detail-page visits needed, unlike the CLIP photo
pilot's per-listing requests).

Cards are parsed directly (not detail pages) — sidesteps the known
Wohnfläche-extraction bug documented in
research/immobilien_de_scraping_findings.md, which was specific to a
duplicate "Fläche"-labeled element on the full detail page; a card's
inner_text() is a small, self-contained block with only one Fläche
value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from playwright.sync_api import sync_playwright

from core.models import ListingData
from phase2.rent_model.model import TrainedRentModel, predict_rent_per_sqm, train
from scraping.parser import _BALCONY_KEYWORDS, _KITCHEN_KEYWORDS, _mentions_any

_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
_SEARCH_URL = "https://www.immobilien.de/kaufen/wohnung/{city_slug}/"
_PRICE_RE = re.compile(r"([\d.,]+)\s*€\s*\n\s*Kaufpreis")
_AREA_RE = re.compile(r"Fläche\s*\n\s*([\d.,]+)\s*m²")
_ROOMS_RE = re.compile(r"Zimmer\s*\n\s*([\d.,]+)")
_PLZ_CITY_RE = re.compile(r"(\d{5})\s+([A-Za-zÄÖÜäöüß\-\s]+?)\s*\n\s*Fläche")


@dataclass
class SaleCandidate:
    href: str
    title: str
    price: float
    area_sqm: float
    rooms: float | None
    plz: str | None
    has_balcony: bool | None
    has_fitted_kitchen: bool | None


@dataclass
class DealSuggestion:
    candidate: SaleCandidate
    listing: ListingData  # for check_object()/analyze_deal() — the same object the rent prediction used
    predicted_rent_monthly: float
    gross_yield: float  # predicted_rent_monthly * 12 / price


def _parse_number(raw: str) -> float:
    # German thousands-separator (.) and decimal comma (,): "8.514,29" -> 8514.29
    return float(raw.replace(".", "").replace(",", "."))


def _parse_sale_card(href: str, text: str) -> SaleCandidate | None:
    price_m = _PRICE_RE.search(text)
    area_m = _AREA_RE.search(text)
    if price_m is None or area_m is None:
        return None
    price = _parse_number(price_m.group(1))
    area = _parse_number(area_m.group(1))
    if price <= 0 or area <= 0:
        return None

    rooms_m = _ROOMS_RE.search(text)
    plz_m = _PLZ_CITY_RE.search(text)
    # The real title is always the line immediately before the price — earlier
    # lines can be promo/amenity tags ("Top Inserat", "Balkon", "Premium").
    lines_before_price = text[: price_m.start()].splitlines()
    title_line = next((line.strip() for line in reversed(lines_before_price) if line.strip()), "")

    return SaleCandidate(
        href=href,
        title=title_line,
        price=price,
        area_sqm=area,
        rooms=_parse_number(rooms_m.group(1)) if rooms_m else None,
        plz=plz_m.group(1) if plz_m else None,
        has_balcony=_mentions_any(text, _BALCONY_KEYWORDS),
        has_fitted_kitchen=_mentions_any(text, _KITCHEN_KEYWORDS),
    )


def fetch_sale_candidates(city_slug: str = "berlin") -> list[SaleCandidate]:
    """One live request to immobilien.de's citywide 'kaufen' search — no
    per-listing detail-page visits, no caching between calls."""
    url = _SEARCH_URL.format(city_slug=city_slug)
    candidates: list[SaleCandidate] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=_USER_AGENT)
        page.goto(url, wait_until="domcontentloaded", timeout=20_000)
        page.wait_for_timeout(1200)
        consent = page.locator("text=Alle zulassen").first
        if consent.count():
            consent.click()
            page.wait_for_timeout(500)

        seen_hrefs: set[str] = set()
        for link in page.locator('a[href*="/wohnen/"]').all():
            href = link.get_attribute("href")
            if not href or href in seen_hrefs:
                continue
            seen_hrefs.add(href)
            candidate = _parse_sale_card(href, link.inner_text())
            if candidate is not None:
                candidates.append(candidate)
        browser.close()
    return candidates


def find_similar_deals(
    budget: float,
    city_slug: str = "berlin",
    max_results: int = 5,
    trained: TrainedRentModel | None = None,
) -> list[DealSuggestion]:
    """Real, currently-listed properties within budget, ranked by predicted
    gross rental yield — the deal-suggestions feature's core query.

    budget (from Buying Power) is the primary filter, not a soft
    preference: candidates priced above it are dropped before ranking, so
    "best yield" never means "unaffordable, but great on paper."
    """
    if trained is None:
        trained = train()

    affordable = [c for c in fetch_sale_candidates(city_slug) if c.price <= budget]

    suggestions = []
    for candidate in affordable:
        listing = ListingData(
            source_url="https://www.immobilien.de" + candidate.href,
            source_site="immobilien.de",
            purchase_price=candidate.price,
            living_area_sqm=candidate.area_sqm,
            rooms=candidate.rooms,
            bundesland="Berlin" if city_slug == "berlin" else None,
            has_balcony=candidate.has_balcony,
            has_fitted_kitchen=candidate.has_fitted_kitchen,
        )
        rent_per_sqm = predict_rent_per_sqm(listing, trained=trained)
        if rent_per_sqm is None:
            continue
        predicted_rent_monthly = rent_per_sqm * candidate.area_sqm
        suggestions.append(DealSuggestion(
            candidate=candidate,
            listing=listing,
            predicted_rent_monthly=predicted_rent_monthly,
            gross_yield=predicted_rent_monthly * 12 / candidate.price,
        ))

    suggestions.sort(key=lambda s: -s.gross_yield)
    return suggestions[:max_results]
