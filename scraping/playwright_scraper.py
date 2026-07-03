"""Primary (and, for now, only) scraper: headless Playwright against
Kleinanzeigen.de listing pages.

Immowelt.de and ImmobilienScout24.de were tested directly and both block
listing detail pages (Immowelt: DataDome CAPTCHA, ImmoScout24: AWS WAF) even
with a real headless browser and stealth tweaks. Kleinanzeigen.de has no bot
protection on listing pages, so it's the only source scraped automatically —
see config.settings.SUPPORTED_SOURCES / MANUAL_ONLY_SOURCES.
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
            raw = _extract_kleinanzeigen(page)
        finally:
            browser.close()

    return to_listing_data(raw, source_url=url, source_site=source)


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
