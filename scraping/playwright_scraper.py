"""Headless Playwright scraper for listing detail pages — Kleinanzeigen.de,
immobilien.de, and Quoka.de (see config.settings.SUPPORTED_SOURCES for why
these three and not others).

Immowelt.de and ImmobilienScout24.de were tested directly and both block
listing detail pages (Immowelt: DataDome CAPTCHA, ImmoScout24: AWS WAF) even
with a real headless browser and stealth tweaks — they and Kalaydo/markt.de
(explicit AGB ban) stay in config.settings.MANUAL_ONLY_SOURCES.
"""

from __future__ import annotations

from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from config.settings import MANUAL_ONLY_SOURCES, SUPPORTED_SOURCES
from core.models import ListingData
from scraping.parser import to_listing_data

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)


class UnsupportedSourceError(Exception):
    """Raised for hosts we know can't be auto-scraped (e.g. Immowelt,
    ImmoScout24) so the orchestrator can skip straight to the manual form
    instead of wasting time on a browser launch that's guaranteed to fail."""


_EXTRACTORS = {}  # populated below, after the per-source functions are defined


def scrape_with_playwright(url: str) -> ListingData:
    source = _detect_source(url)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=_USER_AGENT)
            response = page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            if response is None or response.status >= 400:
                status = response.status if response else "no response"
                raise RuntimeError(f"Listing page returned {status}")

            page.wait_for_timeout(1000)
            _accept_cookies(page, source)
            raw = _EXTRACTORS[source](page)
        finally:
            browser.close()

    return to_listing_data(raw, source_url=url, source_site=source)


def _accept_cookies(page, source: str) -> None:
    selector = {"immobilien.de": "text=Alle zulassen", "quoka.de": "#didomi-notice-agree-button"}.get(source)
    if selector is None:
        return
    consent = page.locator(selector).first
    if consent.count():
        consent.click()
        page.wait_for_timeout(500)


def _detect_source(url: str) -> str:
    """Returns the matched host from SUPPORTED_SOURCES.

    Raises UnsupportedSourceError for known-blocked hosts and ValueError for
    anything else entirely unrecognized.
    """
    host = urlparse(url).netloc.lower().removeprefix("www.")

    for supported in SUPPORTED_SOURCES:
        if host == supported or host.endswith(f".{supported}"):
            return supported

    for manual_only in MANUAL_ONLY_SOURCES:
        if host == manual_only or host.endswith(f".{manual_only}"):
            raise UnsupportedSourceError(
                f"{manual_only} blocks automated scraping — use the manual entry form."
            )

    raise ValueError(f"Unrecognized listing host: {host}")


def _extract_kleinanzeigen(page) -> dict:
    """DOM selectors confirmed against a live Kleinanzeigen.de listing page."""
    title = page.locator("#viewad-title").inner_text().strip()
    price = page.locator("#viewad-price").inner_text().strip()
    locality = page.locator("#viewad-locality").first.inner_text().strip()

    details = page.eval_on_selector_all(
        "#viewad-details .addetailslist--detail",
        """
        (els) => els.map((li) => {
            const valueEl = li.querySelector('.addetailslist--detail--value');
            const value = valueEl ? valueEl.textContent.trim() : null;
            const clone = li.cloneNode(true);
            const v2 = clone.querySelector('.addetailslist--detail--value');
            if (v2) v2.remove();
            const label = clone.textContent.trim();
            return [label, value];
        })
        """,
    )

    description_el = page.locator("#viewad-description-text")
    description = description_el.inner_text().strip() if description_el.count() else ""

    return {
        "title": title,
        "price": price,
        "locality": locality,
        "details": dict(details),
        "description": description,
    }


def _extract_immobilien_de(page) -> dict:
    """DOM selectors confirmed against a live immobilien.de listing page.

    All of the site's `table.si-table` blocks (Kosten, Wohnfläche/Grundstück/
    Bausubstanz, Ausstattung, Energie...) are merged into one details dict —
    each is a clean <td>label</td><td>value</td> row, unambiguous regardless
    of how many tables the page has. This sidesteps the whole-page-text-regex
    bug documented in research/immobilien_de_scraping_findings.md (a second,
    unrelated "Fläche"-labeled value elsewhere on the page corrupted a bare
    regex search) — DOM-scoped table rows don't have that ambiguity."""
    title = page.locator("h1").first.inner_text().strip()
    locality_el = page.locator(".si-address__city").first
    locality = locality_el.inner_text().strip() if locality_el.count() else ""

    detail_pairs = page.eval_on_selector_all(
        "table.si-table tr",
        """
        (rows) => rows.map((tr) => {
            const tds = tr.querySelectorAll('td');
            if (tds.length !== 2) return null;
            return [tds[0].textContent.trim(), tds[1].textContent.trim()];
        }).filter(Boolean)
        """,
    )
    details = dict(detail_pairs)

    description_el = page.locator("#section-beschreibung-body")
    description = description_el.inner_text().strip() if description_el.count() else ""

    return {
        "title": title,
        "price": details.get("Kaufpreis"),
        "locality": locality,
        "details": details,
        "description": description,
    }


# Quoka's own labels for area/rooms differ from Kleinanzeigen/immobilien.de's
# ("Wohnfläche (qm)" not "Wohnfläche", "Zimmerzahl" not "Zimmer") — remapped
# here so the same shared to_listing_data() (parser.py) can read all three.
_QUOKA_KEY_MAP = {"Wohnfläche (qm)": "Wohnfläche", "Zimmerzahl": "Zimmer"}


def _extract_quoka(page) -> dict:
    """DOM selectors confirmed against a live Quoka.de listing page."""
    title = page.locator("h1").first.inner_text().strip()

    detail_pairs = page.eval_on_selector_all(
        ".article-attributes .attribute-item",
        """
        (items) => items.map((item) => {
            const label = item.querySelector('.attribute-label');
            const value = item.querySelector('.attribute-value');
            if (!label || !value) return null;
            return [label.textContent.trim(), value.textContent.trim()];
        }).filter(Boolean)
        """,
    )
    details = {_QUOKA_KEY_MAP.get(k, k): v for k, v in detail_pairs}

    price_el = page.locator(".product-price").first
    price = None
    if price_el.count():
        price = price_el.inner_text().split("EUR")[0].strip().replace(" ", "")

    plz = details.get("PLZ", "")
    # The location paragraph also has a "Auf der Karte ansehen" map link mixed
    # in — only the breadcrumb-style a.maincolor links (city/district names)
    # are wanted, not the whole paragraph's text. Scoped to the first
    # map-marker's own parent so an unrelated widget elsewhere on the page
    # can't contribute stray a.maincolor text.
    marker_el = page.locator(".fa-map-marker").first
    city = ""
    if marker_el.count():
        city_parts = marker_el.evaluate(
            "el => Array.from(el.parentElement.querySelectorAll('a.maincolor')).map(a => a.textContent.trim())"
        )
        city = " ".join(dict.fromkeys(city_parts))
    locality = f"{plz} {city}".strip()

    description_el = page.locator(".article-description")
    description = description_el.inner_text().strip() if description_el.count() else ""

    return {
        "title": title,
        "price": price,
        "locality": locality,
        "details": details,
        "description": description,
    }


_EXTRACTORS.update({
    "kleinanzeigen.de": _extract_kleinanzeigen,
    "immobilien.de": _extract_immobilien_de,
    "quoka.de": _extract_quoka,
})
