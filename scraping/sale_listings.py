"""Live search for real, currently-listed FOR-SALE properties on
immobilien.de and Quoka.de — the deal-suggestions feature's data source.

Deliberately NOT Kleinanzeigen: this session's rent-comp collection
already leans on Kleinanzeigen and showed soft rate-limiting under
repeated sequential requests, so this live-query feature is kept on two
other sites (see research/german_real_estate_platforms_scraping.md —
both AGB-checked, no crawler/bot prohibition found).

Deliberately NOT a stored dataset (unlike phase2/rent_model/data/
training_data.csv): a for-sale listing can be sold within days, so
every call here is a fresh, real-time fetch of what's actually on the
market right now — nothing is cached between calls.

immobilien.de: cards on the citywide search page already carry
price/area/rooms — one request gets every candidate, no per-listing
detail-page visits. Cards are parsed directly (not detail pages) —
sidesteps the known Wohnfläche-extraction bug documented in
research/immobilien_de_scraping_findings.md, which was specific to a
duplicate "Fläche"-labeled element on the full detail page; a card's
inner_text() is a small, self-contained block with only one Fläche
value.

Quoka.de: unlike immobilien.de, its search-result cards don't reliably
carry a parseable price/area line (format varies card to card), and the
category mixes real offers with Gesuch ("looking to buy") ads — same
data-quality issue found for its rental category
(research/quoka_scraping_findings.md). So candidates are collected in
two passes: the category page for hrefs + a title-keyword Gesuch filter
(cheap, no extra requests), then one detail-page visit per surviving
candidate, reusing scraping.get_listing() (the same pipeline Object
Check uses) rather than duplicating parsing logic. Quoka's real yield
for this category is small (~4 listings for all of Berlin at last
check), so this stays a handful of extra requests, not a bulk crawl.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from playwright.sync_api import sync_playwright

from core.models import ListingData
from phase2.rent_model.model import TrainedRentModel, predict_rent_per_sqm, train
from scraping.parser import _BALCONY_KEYWORDS, _KITCHEN_KEYWORDS, _is_provisionsfrei, _mentions_any, to_listing_data
from scraping.playwright_scraper import _accept_cookies, _extract_quoka
from scraping.rent_comps import extract_plz

_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
_IMMOBILIEN_DE_SEARCH_URL = "https://www.immobilien.de/kaufen/wohnung/{city_slug}/"
_PRICE_RE = re.compile(r"([\d.,]+)\s*€\s*\n\s*Kaufpreis")
_AREA_RE = re.compile(r"Fläche\s*\n\s*([\d.,]+)\s*m²")
_ROOMS_RE = re.compile(r"Zimmer\s*\n\s*([\d.,]+)")
_PLZ_CITY_RE = re.compile(r"(\d{5})\s+([A-Za-zÄÖÜäöüß\-\s]+?)\s*\n\s*Fläche")

# Only Berlin's Quoka "eigentumswohnungen" category URL has been confirmed —
# see research/quoka_scraping_findings.md for the general URL pattern found.
_QUOKA_SEARCH_URLS = {
    "berlin": "https://www.quoka.de/anzeigen/immobilienmarkt/immobilien/immobilien-eigentumswohnungen/berlin/berlin/",
}
_GESUCH_KEYWORDS = ("suche ", "suchen ", "gesucht", "gesuch ")

# "Vermietet" (sold with a sitting tenant) matters a lot for yield: German law
# (§566 BGB, "Kauf bricht nicht Miete") means a buyer inherits the existing
# tenancy at whatever rent that tenant already has — often below current
# market asking rent — not the market-rate figure the rent model predicts
# for a fresh listing. "Unvermietet"/"nicht vermietet" contain the same
# substring, so the negation check must run first.
_TENANT_OCCUPIED_NEGATION = ("unvermietet", "nicht vermietet")


def _is_tenant_occupied(text: str | None) -> bool | None:
    if not text:
        return None
    low = text.lower()
    if any(neg in low for neg in _TENANT_OCCUPIED_NEGATION):
        return False
    if "vermietet" in low:
        return True
    return None


@dataclass
class SaleCandidate:
    href: str  # full, absolute URL — sources differ, so this is never relative
    source: str  # "immobilien.de" | "quoka.de"
    title: str
    price: float
    area_sqm: float
    rooms: float | None
    plz: str | None
    has_balcony: bool | None
    has_fitted_kitchen: bool | None
    is_tenant_occupied: bool | None  # see _is_tenant_occupied — None means not mentioned either way
    is_provisionsfrei: bool | None  # see _is_provisionsfrei (scraping/parser.py) — None means not mentioned either way
    # None here means "unknown", which the rent model treats the same as a
    # real, known 1949-2009 (Bestand) build — it does NOT get a boosted
    # calibration ratio like Neubau (see phase2/rent_model/model.py's
    # _compute_calibration_ratios). immobilien.de's search-result cards
    # never carry this (only the detail page does, not fetched here — see
    # module docstring); Quoka's does, since a detail page is already
    # visited per candidate for other fields.
    year_built: int | None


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
        href="https://www.immobilien.de" + href,
        source="immobilien.de",
        title=title_line,
        price=price,
        area_sqm=area,
        rooms=_parse_number(rooms_m.group(1)) if rooms_m else None,
        plz=plz_m.group(1) if plz_m else None,
        has_balcony=_mentions_any(text, _BALCONY_KEYWORDS),
        has_fitted_kitchen=_mentions_any(text, _KITCHEN_KEYWORDS),
        # The whole card text, title included — "Vermietet!" and
        # "Provisionsfrei" are very often the very first word of the title
        # itself, not buried in prose.
        is_tenant_occupied=_is_tenant_occupied(text),
        is_provisionsfrei=_is_provisionsfrei(text, None, {}),
        year_built=None,  # not present on the card — see SaleCandidate.year_built
    )


def _fetch_immobilien_de_candidates(city_slug: str) -> list[SaleCandidate]:
    """One live request to immobilien.de's citywide 'kaufen' search — no
    per-listing detail-page visits, no caching between calls."""
    url = _IMMOBILIEN_DE_SEARCH_URL.format(city_slug=city_slug)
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


def _fetch_quoka_candidates(city_slug: str) -> list[SaleCandidate]:
    """Quoka's category page for hrefs + a cheap title filter, then one
    detail-page visit per surviving candidate (see module docstring for why
    — card-level price/area isn't reliably parseable here, unlike
    immobilien.de). Small, bounded request count: this category's real
    inventory for a city is typically single digits.

    Uses _extract_quoka() directly (not the higher-level get_listing()) so
    the raw title/description text is available for _is_tenant_occupied —
    get_listing()'s ListingData return doesn't carry those through."""
    search_url = _QUOKA_SEARCH_URLS.get(city_slug)
    if search_url is None:
        return []

    candidates: list[SaleCandidate] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=_USER_AGENT)
        page.goto(search_url, wait_until="domcontentloaded", timeout=20_000)
        page.wait_for_timeout(1200)
        _accept_cookies(page, "quoka.de")

        seen: set[str] = set()
        hrefs: list[str] = []
        for card in page.locator("div.article-item").all():
            link = card.locator('a[href*="/anzeige/"]').first
            href = link.get_attribute("href") if link.count() else None
            if not href or href in seen:
                continue
            if any(kw in card.inner_text().lower() for kw in _GESUCH_KEYWORDS):
                continue
            seen.add(href)
            hrefs.append(href)

        for href in hrefs:
            try:
                page.goto(href, wait_until="domcontentloaded", timeout=20_000)
                page.wait_for_timeout(800)
                _accept_cookies(page, "quoka.de")
                raw = _extract_quoka(page)
            except Exception:
                continue
            listing = to_listing_data(raw, source_url=href, source_site="quoka.de")
            if listing.purchase_price is None or listing.living_area_sqm is None:
                continue
            candidates.append(SaleCandidate(
                href=href,
                source="quoka.de",
                title=raw["title"],
                price=listing.purchase_price,
                area_sqm=listing.living_area_sqm,
                rooms=listing.rooms,
                plz=extract_plz(listing.location),
                has_balcony=listing.has_balcony,
                has_fitted_kitchen=listing.has_fitted_kitchen,
                is_tenant_occupied=_is_tenant_occupied(raw["title"] + " " + raw.get("description", "")),
                is_provisionsfrei=listing.is_provisionsfrei,
                year_built=listing.year_built,  # to_listing_data already parsed it from this same detail-page visit
            ))
        browser.close()
    return candidates


def fetch_sale_candidates(city_slug: str = "berlin") -> list[SaleCandidate]:
    """Combined live search across both AGB-legal sale-listing sources —
    see module docstring for why each is fetched differently."""
    return _fetch_immobilien_de_candidates(city_slug) + _fetch_quoka_candidates(city_slug)


def fetch_photo_urls(candidate: SaleCandidate) -> list[str]:
    """One extra detail-page visit, on demand only (see pages/7_Deal_Suggestions.py
    — this isn't called for every candidate automatically, only when the
    user explicitly asks to score one). Site-specific photo URL patterns
    confirmed by direct inspection this session (immobilien.de:
    research/immobilien_de_scraping_findings.md; Quoka: research/quoka_scraping_findings.md)."""
    url_marker = "estate_attachments" if candidate.source == "immobilien.de" else "s3.quoka.de/quoka/"
    urls: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=_USER_AGENT)
        page.goto(candidate.href, wait_until="domcontentloaded", timeout=20_000)
        page.wait_for_timeout(1000)
        _accept_cookies(page, candidate.source)
        for img in page.locator("img").all():
            src = img.get_attribute("src")
            if src and url_marker in src:
                urls.append(src if src.startswith("http") else "https://www." + candidate.source + src)
        browser.close()
    return urls


def find_similar_deals(
    budget: float,
    city_slug: str = "berlin",
    max_results: int = 5,
    trained: TrainedRentModel | None = None,
    sort_by: str = "yield",
) -> list[DealSuggestion]:
    """Real, currently-listed properties within budget, ranked by predicted
    gross rental yield (default) or by price descending — the deal-
    suggestions feature's core query.

    budget (from Buying Power) is the primary filter, not a soft
    preference: candidates priced above it are dropped before ranking, so
    "best yield" never means "unaffordable, but great on paper."

    sort_by="yield" (default) ranks by predicted gross rental yield — real
    gap found manually 2026-07-12: gross yield (rent/price) is
    structurally higher for smaller/cheaper units (same effect documented
    in phase2/rent_model/model.py — small units carry a real per-sqm rent
    premium), so with max_results this small, a high-budget user cutting
    off at top-5-by-yield could see only cheap listings even though much
    pricier ones were affordable and never got a chance to rank.
    sort_by="price" instead ranks by price descending — closest to the
    full budget first, for a user who explicitly wants to deploy the
    whole amount rather than optimize yield alone.

    Tenant-occupied ("vermietet") listings are dropped entirely, not just
    flagged — the rent model predicts a market-rate, new-tenancy rent, but
    §566 BGB means a buyer inherits the sitting tenant's real (often lower)
    rent instead. There's nothing to meaningfully rank there without that
    real figure, which isn't available from the listing.
    """
    if trained is None:
        trained = train()

    affordable = [
        c for c in fetch_sale_candidates(city_slug)
        if c.price <= budget and not c.is_tenant_occupied
    ]

    suggestions = []
    for candidate in affordable:
        listing = ListingData(
            source_url=candidate.href,
            source_site=candidate.source,
            purchase_price=candidate.price,
            living_area_sqm=candidate.area_sqm,
            rooms=candidate.rooms,
            year_built=candidate.year_built,
            plz=candidate.plz,
            bundesland="Berlin" if city_slug == "berlin" else None,
            has_balcony=candidate.has_balcony,
            has_fitted_kitchen=candidate.has_fitted_kitchen,
            is_provisionsfrei=candidate.is_provisionsfrei,
        )
        rent_per_sqm = predict_rent_per_sqm(listing, trained=trained, city=city_slug)
        if rent_per_sqm is None:
            continue
        predicted_rent_monthly = rent_per_sqm * candidate.area_sqm
        suggestions.append(DealSuggestion(
            candidate=candidate,
            listing=listing,
            predicted_rent_monthly=predicted_rent_monthly,
            gross_yield=predicted_rent_monthly * 12 / candidate.price,
        ))

    if sort_by == "price":
        suggestions.sort(key=lambda s: -s.candidate.price)
    else:
        suggestions.sort(key=lambda s: -s.gross_yield)
    return suggestions[:max_results]
