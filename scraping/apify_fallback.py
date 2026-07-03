"""Fallback scraper via the Apify API — NOT currently wired into the
orchestrator (see scraping/__init__.py).

Immowelt/ImmoScout24 block direct Playwright scraping outright (DataDome /
AWS WAF), so for now those URLs go straight to the manual form and
Kleinanzeigen.de (unprotected) is scraped directly. This module is a
placeholder for later: if Immowelt/ImmoScout24 support is worth the cost of
a paid unblocking service once the rest of the app is functional, wire this
in as get_listing()'s fallback. Requires APIFY_API_TOKEN (config.settings).
"""

from __future__ import annotations

from core.models import ListingData


def scrape_with_apify(url: str) -> ListingData:
    """Calls the appropriate Apify actor for the listing's source site and
    normalizes the response into a ListingData. Raises on failure so the
    orchestrator can fall back to the manual input form."""
    raise NotImplementedError
