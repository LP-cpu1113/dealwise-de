"""Scraping orchestrator.

Public entry point used by pages/2_Object_Check.py. Callers should only ever
import `get_listing` from this package — never reach into the submodules
directly, so the fallback chain stays in one place.

Current chain: Kleinanzeigen.de via Playwright only. Immowelt/ImmoScout24
are known-blocked (see scraping/playwright_scraper.py) and go straight to the
manual form. apify_fallback.py exists as a skeleton for later, once the app
is fully functional and it's worth paying for a bypass service for those two
sites — it is not wired in yet.
"""

from __future__ import annotations

from core.models import ListingData
from scraping.playwright_scraper import scrape_with_playwright


class ScrapingFailed(Exception):
    """Raised when scraping fails for any reason (blocked, timeout, layout
    change, unsupported host). Callers (pages/2_Object_Check.py) should catch
    this and fall back to the manual input form — never show a blank screen."""


def get_listing(url: str) -> ListingData:
    try:
        return scrape_with_playwright(url)
    except Exception as e:
        raise ScrapingFailed(str(e)) from e
