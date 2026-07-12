"""Comparable rent lookup via Kleinanzeigen.de's own rental listings.

Finds real, current rental listings near a target property to estimate
market rent — far more precise than a state-level average, since it reflects
the actual local market down to the postal code, rather than a Bundesland-wide
mean that can hide large intra-state or intra-city variation (e.g. a state
average can differ from its own capital city by 2x, and different districts
of the same city can differ just as much).
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

import httpx
from playwright.sync_api import sync_playwright

from core.models import ListingData
from core.object_check import estimate_market_rent as _fallback_estimate_market_rent
from phase2.rent_model.model import predict_rent_per_sqm
from scraping.parser import parse_area, parse_price

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)
_AREA_TOLERANCE = 0.35   # only use comps within +/-35% of the target living area
_ROOM_TOLERANCE = 1.0    # only use comps within +/-1 room, when room count is known
_MIN_COMPS = 3           # below this, a median isn't reliable enough to trust
_PLZ_RE = re.compile(r"\b(\d{5})\b")
_COMP_RE = re.compile(r"([\d.,]+)\s*m²\s*·\s*([\d.,]+)\s*Zi\..*?([\d.,]+)\s*€", re.DOTALL)

# Furnished/short-term lets (möbliert, Wohnen auf Zeit, sublets) command very
# different rents than a standard unfurnished long-term lease — mixing them
# into the comp pool would skew the median. Excluded by keyword, since search
# result cards don't expose a structured "furnished" flag to filter on.
#
# "vermietet"/"bereits vermietet" cards are excluded too: those reflect an
# existing tenancy's Bestandsmiete (rent under a contract that may be 10-20+
# years old), not a current Angebotsmiete/Neuvertragsmiete — German rent
# control (Mietpreisbremse) caps annual increases for sitting tenants, so a
# long-standing contract can sit well below what the same unit would fetch
# on the market today. Mixing the two would understate the real comp rent.
#
# WBS-restricted (Wohnberechtigungsschein) / geförderter Wohnungsbau listings
# are excluded too: legally rent-capped social housing, not free-market rent
# at all — mixing them in understates the comp rent for the same reason as
# above, found via a real example while investigating why a small Neubau
# unit's predicted rent looked low (14/4358 rows in training_data.csv turned
# out to mention this, 2/177 of the Neubau-tagged subset).
_EXCLUDE_KEYWORDS = (
    "möbliert", "moebliert", "wohnen auf zeit", "wg-zimmer",
    "untermiete", "zwischenmiete", "befristet",
    "vermietet", "bereits vermietet",
    "wbs", "wohnberechtigungsschein", "sozialwohnung", "gefördert", "förderung",
    # "Gesuch" (tenant-side wanted ad) and swap/exchange cards were being
    # scraped and median'd in alongside real landlord offers — a real bug
    # found manually 2026-07-12 (Lichtenrade, PLZ 12309): of 5 "comps" that
    # passed the size/room filter, 2 were swap posts (not a market price at
    # all, a barter) and 3 were wanted-ad posts stating a prospective
    # tenant's own budget, two of which said outright "Jobcenter würde die
    # Miete übernehmen" (a Jobcenter Kosten-der-Unterkunft cap, not a market
    # rent) — median of that contaminated set was 504€ for a real unit worth
    # far more. Both "Gesuch" (Kleinanzeigen's own literal category tag on
    # every such card, not buried in free text) and "Tauschwohnung" are
    # structural matches; "wohnungsswap" and "wir suchen" cover the same two
    # categories phrased without the formal tag, found in the same session
    # once the first two keywords were added and a couple of contaminated
    # cards still slipped through.
    "gesuch", "tauschwohnung", "wohnungsswap", "wir suchen",
    # "wg-zimmer" (hyphenated) missed a real card titled "...(WG)..." — a
    # single room in a shared flat, not comparable to a whole apartment
    # (very different €/m² dynamics: shared kitchen/bath, per-room not
    # per-unit pricing). Same session, same PLZ 12309 search.
    "(wg)",
)

# Old (pre-war) vs. new construction rent very differently. Rental listing
# detail pages don't carry a Baujahr field at all (checked directly — only
# "kaufen" listings do), so exact year matching isn't possible even by
# visiting each comp's own page. But titles often say "Altbau"/"Neubau"
# explicitly, and that's already in the search-card text we scrape — free,
# no extra requests. Only used to reject a clear mismatch; a comp that
# states neither is kept (absence of a tag isn't evidence either way).
_NEUBAU_YEAR_THRESHOLD = 2010
_ALTBAU_YEAR_THRESHOLD = 1949


def estimate_rent(listing: ListingData) -> tuple[float | None, str]:
    """Best-available monthly rent estimate, with a transparent source label:
      1. The listing's own stated rent.
      2. A median from real, current comparable Kleinanzeigen rental
         listings near the property (same postal code, similar size) — most
         precise, but needs enough live comps nearby (_MIN_COMPS) to trust.
      3. phase2/rent_model's hedonic regression (trained on real comps
         across 12 Bundesländer, see phase2/rent_model/model.py) — used when
         there aren't enough live comps for tier 2's median, but there's
         still a living area to predict a rate for.
      4. core.object_check's Bundesland-average / yield-based fallback.
    """
    if listing.listed_rent:
        return listing.listed_rent, "the listing's own stated rent"

    plz = extract_plz(listing.location)
    if plz and listing.living_area_sqm:
        target_era = era_from_year(listing.year_built)
        rent_per_sqm = find_comparable_rent_per_sqm(plz, listing.living_area_sqm, listing.rooms, target_era)
        if rent_per_sqm is not None:
            return listing.living_area_sqm * rent_per_sqm, "real comparable rentals nearby (Kleinanzeigen)"

    if listing.living_area_sqm:
        # plz (just extracted above) feeds predict_rent_per_sqm's real
        # distance-from-center-km lookup — listing.plz itself is usually
        # unset (to_listing_data doesn't parse it from raw.locality), so
        # without this the model always assumed distance=0 (city center)
        # for every prediction, a real bug found manually 2026-07-09.
        listing_for_prediction = listing.model_copy(update={"plz": plz}) if plz else listing
        predicted_rent_per_sqm = predict_rent_per_sqm(listing_for_prediction)
        if predicted_rent_per_sqm is not None:
            return listing.living_area_sqm * predicted_rent_per_sqm, "a trained hedonic regression model"

    fallback = _fallback_estimate_market_rent(listing)
    if fallback is None:
        return None, "unknown"
    source = "a Bundesland-average rent/m²" if listing.living_area_sqm else "an assumed rental yield"
    return fallback, source


def fetch_raw_comps(
    plz: str, max_pages: int = 1
) -> list[tuple[float, float, float | None, str | None, str]] | None:
    """(price, area_sqm, rooms, era, card_text) tuples for every current
    Kleinanzeigen rental listing near `plz`, unfiltered by target
    size/rooms/era — the building block both find_comparable_rent_per_sqm
    (single-listing estimate, always page 1 only — a live single-property
    estimate doesn't need deep pagination) and phase2/rent_model's training
    data collection (which passes a higher max_pages for statistical depth)
    use. card_text is the raw card text (title + description snippet),
    kept for NLP feature work. None if the postal code can't be resolved or
    the scrape fails."""
    location_id = _resolve_location_id(plz)
    if location_id is None:
        return None
    try:
        return _fetch_rental_comps(plz, location_id, max_pages=max_pages)
    except Exception:
        return None


def find_comparable_rent_per_sqm(
    plz: str,
    target_area_sqm: float,
    target_rooms: float | None = None,
    target_era: str | None = None,
) -> float | None:
    """Median EUR/m² asking rent from current Kleinanzeigen rental listings
    near `plz`, filtered to a similar size, room count, and construction era
    (old/"altbau" vs. new/"neubau" — see `era_from_year`) as the target, and
    excluding furnished/short-term listings. Returns None if the postal code
    can't be resolved, the scrape fails, or too few comparable listings are
    found (rather than trust a shaky 1-2-listing median).
    """
    comps = fetch_raw_comps(plz)
    if comps is None:
        return None

    filtered = [
        price / area
        for price, area, rooms, era, _text in comps
        if area > 0
        and abs(area - target_area_sqm) / target_area_sqm <= _AREA_TOLERANCE
        and (target_rooms is None or rooms is None or abs(rooms - target_rooms) <= _ROOM_TOLERANCE)
        and (target_era is None or era is None or era == target_era)
    ]
    if len(filtered) < _MIN_COMPS:
        return None

    return statistics.median(filtered)


def era_from_year(year_built: int | None) -> str | None:
    """"altbau" | "neubau" | None (ambiguous / unknown)."""
    if year_built is None:
        return None
    if year_built < _ALTBAU_YEAR_THRESHOLD:
        return "altbau"
    if year_built >= _NEUBAU_YEAR_THRESHOLD:
        return "neubau"
    return None


def _era_from_text(text: str) -> str | None:
    low = text.lower()
    if "altbau" in low:
        return "altbau"
    if "neubau" in low:
        return "neubau"
    return None


def extract_plz(location: str | None) -> str | None:
    if not location:
        return None
    match = _PLZ_RE.search(location)
    return match.group(1) if match else None


def _resolve_location_id(plz: str) -> str | None:
    """Kleinanzeigen's own location-suggestion endpoint resolves a postal
    code to the internal location ID needed to build a search URL."""
    try:
        response = httpx.get(
            "https://www.kleinanzeigen.de/s-ort-empfehlungen.json",
            params={"query": plz},
            headers={"User-Agent": _USER_AGENT},
            timeout=10.0,
        )
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None

    for key, label in response.json().items():
        if key != "_0" and plz in label:
            return key.lstrip("_")
    return None


def _fetch_rental_comps(
    plz: str, location_id: str, max_pages: int = 1
) -> list[tuple[float, float, float | None, str | None, str]]:
    """Scrapes (price, living_area_sqm, rooms, era, card_text) tuples from
    current Kleinanzeigen "Wohnung mieten" listings in the given location,
    skipping furnished/short-term listings (see _EXCLUDE_KEYWORDS).

    max_pages: how many search-result pages to fetch (page 2+ uses the
    "s-seite:N/..." URL segment, confirmed against a live page before this
    was added — each page holds ~25 cards). Stops early if a page returns
    no cards at all (end of real results), rather than always fetching
    max_pages requests regardless of how many listings actually exist."""
    comps: list[tuple[float, float, float | None, str | None, str]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=_USER_AGENT)
            for page_num in range(1, max_pages + 1):
                url = (
                    f"https://www.kleinanzeigen.de/s-wohnung-mieten/{plz}/c203l{location_id}"
                    if page_num == 1
                    else f"https://www.kleinanzeigen.de/s-seite:{page_num}/wohnung-mieten/{plz}/c203l{location_id}"
                )
                page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                page.wait_for_timeout(1000)
                card_texts = page.locator("article.aditem").all_inner_texts()
                if not card_texts:
                    break
                for text in card_texts:
                    if any(keyword in text.lower() for keyword in _EXCLUDE_KEYWORDS):
                        continue
                    comp = _parse_comp(text)
                    if comp is not None:
                        comps.append(comp)
        finally:
            browser.close()

    return comps


def _parse_comp(card_text: str) -> tuple[float, float, float | None, str | None, str] | None:
    """Extracts (price, area, rooms, era, card_text) from a listing card's
    text, e.g. "...\\nAltbauwohnung...\\n89,14 m² · 3 Zi.\\n2.585 €" ->
    (2585.0, 89.14, 3.0, "altbau", "...\\nAltbauwohnung...")."""
    match = _COMP_RE.search(card_text)
    if not match:
        return None

    area_str, rooms_str, price_str = match.groups()
    area = parse_area(area_str)
    rooms = parse_area(rooms_str)
    price = parse_price(price_str)
    if area is None or price is None or area <= 0:
        return None
    return price, area, rooms, _era_from_text(card_text), card_text


# ── Detail-page comp collection (checktags, costs, renovation/energy/year) ──
#
# fetch_raw_comps/_fetch_rental_comps above only ever reads the SEARCH
# RESULT CARD text (article.aditem) — cheap (~25 listings/request) but
# card text only has price/area/rooms and a short description snippet.
# Session 2026-07-12: manually inspected real Kleinanzeigen "Wohnung
# mieten" detail pages and found a second structured block, #viewad
# -configuration > ul.checktaglist > li.checktag, that a listing's own
# search card never carries — a much more reliable source (self-reported
# checkbox, not keyword-search over free text) for Altbau/Neubau/Balkon/
# Einbauküche/Aufzug, plus two genuinely new signals (Garten/-mitnutzung,
# Garage/Stellplatz) that free-text keyword search couldn't get before at
# all. #viewad-details itself also carries Nebenkosten/Heizkosten/
# Warmmiete on most listings (confirmed: 13/15 in one real sample) —
# real, distinct euro amounts on real listings, not always present but
# not "sviestas sviestuotas" either.
#
# Real (year_built), Energieklasse: still confirmed absent even from full
# free-text descriptions in the vast majority of listings (verified
# 2026-07-12 against real samples) — has_energy_info/year_built_mentioned
# below are therefore best-effort "was something like this mentioned"
# flags (~7-27% coverage in samples checked), not reliable value
# extraction, unlike the checktag-based fields above.
#
# fetch_detailed_comps visits each listing's own detail page (not just the
# card) to get this — ~1 request per listing instead of ~1 per 25, so it
# is deliberately NOT used by find_comparable_rent_per_sqm's live,
# user-facing single-property lookup (that stays on the cheap card-only
# path). Only for phase2/rent_model's training data collection, called
# with a generous delay_seconds between detail-page requests and, per an
# explicit user decision 2026-07-12, scoped to Berlin/Brandenburg
# postal codes only for now — not the full 50-city list used elsewhere in
# this app.
_CHECKTAG_SELECTOR = "#viewad-configuration li.checktag"
_DETAIL_KV_SELECTOR = "#viewad-details .addetailslist--detail"
_DESCRIPTION_SELECTOR = "#viewad-description-text"
_TITLE_SELECTOR = "#viewad-title"

_RENOVATION_KEYWORDS = ("renoviert", "saniert", "kernsaniert")
_ENERGY_INFO_KEYWORDS = ("energieausweis", "energieeffizienz", "energieklasse", "kwh")
# Anchored to a construction-specific word, not a bare year — a bare
# \d{4} search over free text mostly matches "Verfügbar ab 01.08.2026"
# (move-in date) or a Neubau's "Fertigstellung 2026" (completion date),
# not Baujahr (real gap found manually 2026-07-12: 6/15 listings had SOME
# 4-digit number in text, but only 1/15 was a genuine construction year —
# "Baujahr laut Energieausweis: 2016").
_YEAR_MENTION_RE = re.compile(
    r"(?:baujahr|erbaut|errichtet)\D{0,15}((?:18|19|20)\d{2})", re.IGNORECASE
)


@dataclass
class DetailedComp:
    price: float
    area_sqm: float
    rooms: float | None
    is_altbau: bool
    is_neubau: bool
    has_balcony: bool
    has_fitted_kitchen: bool
    has_elevator: bool
    has_garden: bool
    has_parking: bool
    is_moebliert: bool
    nebenkosten_monthly: float | None
    heizkosten_monthly: float | None
    warmmiete_monthly: float | None
    has_recent_renovation: bool
    has_energy_info: bool
    year_built_mentioned: int | None
    card_text: str
    detail_url: str


def _parse_detail_page_tags(page) -> dict[str, bool]:
    tags = {t.strip().lower() for t in page.locator(_CHECKTAG_SELECTOR).all_inner_texts()}
    return {
        "is_altbau": "altbau" in tags,
        "is_neubau": "neubau" in tags,
        "has_balcony": "balkon" in tags or "terrasse" in tags,
        "has_fitted_kitchen": "einbauküche" in tags,
        "has_elevator": "aufzug" in tags,
        "has_garden": "garten/-mitnutzung" in tags,
        "has_parking": "garage/stellplatz" in tags,
        "is_moebliert": "möbliert/teilmöbliert" in tags,
    }


def _parse_detail_page_costs(page) -> dict[str, float | None]:
    values: dict[str, str] = {}
    for item in page.locator(_DETAIL_KV_SELECTOR).all_inner_texts():
        parts = item.split("\n")
        if len(parts) >= 2:
            values[parts[0].strip()] = parts[1].strip()
    return {
        "nebenkosten_monthly": parse_price(values["Nebenkosten"]) if "Nebenkosten" in values else None,
        "heizkosten_monthly": parse_price(values["Heizkosten"]) if "Heizkosten" in values else None,
        "warmmiete_monthly": parse_price(values["Warmmiete"]) if "Warmmiete" in values else None,
    }


def _parse_detail_page_text_signals(page) -> dict[str, bool | int | None]:
    title = page.locator(_TITLE_SELECTOR).inner_text() if page.locator(_TITLE_SELECTOR).count() else ""
    desc = page.locator(_DESCRIPTION_SELECTOR).inner_text() if page.locator(_DESCRIPTION_SELECTOR).count() else ""
    full_text = f"{title} {desc}"
    low = full_text.lower()
    year_match = _YEAR_MENTION_RE.search(full_text)
    return {
        "has_recent_renovation": any(kw in low for kw in _RENOVATION_KEYWORDS),
        "has_energy_info": any(kw in low for kw in _ENERGY_INFO_KEYWORDS),
        "year_built_mentioned": int(year_match.group(1)) if year_match else None,
    }


def fetch_detailed_comps(
    plz: str, max_pages: int = 1, delay_seconds: float = 2.0
) -> list[DetailedComp] | None:
    """Like fetch_raw_comps, but visits each listing's own detail page for
    checktag/cost/renovation/energy/year signals a search-result card never
    carries (see module comment above this function's block). Much slower
    (~1 request per listing, not per page) — for phase2/rent_model's
    training data collection only, not the live single-property lookup.

    delay_seconds: wait between each detail-page request (deliberately
    generous, not just the 1s used for search-result pages — this hits the
    same site far more often per run) — a real user decision 2026-07-12
    after this same site got mistakenly suspected of blocking us earlier
    in the same session (it wasn't; a scraper filter bug was)."""
    location_id = _resolve_location_id(plz)
    if location_id is None:
        return None

    results: list[DetailedComp] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=_USER_AGENT)
                for page_num in range(1, max_pages + 1):
                    url = (
                        f"https://www.kleinanzeigen.de/s-wohnung-mieten/{plz}/c203l{location_id}"
                        if page_num == 1
                        else f"https://www.kleinanzeigen.de/s-seite:{page_num}/wohnung-mieten/{plz}/c203l{location_id}"
                    )
                    page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                    page.wait_for_timeout(1000)
                    cards = page.locator("article.aditem")
                    count = cards.count()
                    if count == 0:
                        break
                    card_data = []
                    for i in range(count):
                        card = cards.nth(i)
                        text = card.inner_text()
                        if any(keyword in text.lower() for keyword in _EXCLUDE_KEYWORDS):
                            continue
                        href = card.locator("a.ellipsis").first.get_attribute("href")
                        if href:
                            card_data.append((text, href))

                    for text, href in card_data:
                        comp = _parse_comp(text)
                        if comp is None:
                            continue
                        price, area, rooms, _era, card_text = comp
                        page.goto("https://www.kleinanzeigen.de" + href, wait_until="domcontentloaded", timeout=15_000)
                        page.wait_for_timeout(int(delay_seconds * 1000))
                        tags = _parse_detail_page_tags(page)
                        costs = _parse_detail_page_costs(page)
                        text_signals = _parse_detail_page_text_signals(page)
                        results.append(
                            DetailedComp(
                                price=price,
                                area_sqm=area,
                                rooms=rooms,
                                card_text=card_text,
                                detail_url=href,
                                **tags,
                                **costs,
                                **text_signals,
                            )
                        )
                    # go back to the search results page before the next page_num iteration
                    page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                    page.wait_for_timeout(1000)
            finally:
                browser.close()
    except Exception:
        return results if results else None

    return results
