"""Scrapes each bank's own published Sollzinsbindung representative example(s).

Real, current mortgage rates — refreshed at most once a month (see
CACHE_MAX_AGE_DAYS). This is a low-frequency, respectful scrape of public
marketing pages that German banks are legally required to publish (PAngV /
Preisangabenverordnung) — not authenticated, not personal data. robots.txt
was checked for all 5 domains before writing this; none disallow these paths.

Only banks with a genuine static, directly-published representative example
are included. Several well-known banks (ING, DKB, Deutsche Bank) render their
rate example via a JS calculator widget with no static fallback in the page
HTML — confirmed by direct inspection — so they're intentionally excluded
here rather than scraping a stale or wrong number.

Each bank publishes only ONE (or a handful of) representative example(s),
not a full 10/15/20/25/30-year ladder like our internal ASSUMED_INTEREST_RATES
— that's a PAngV requirement (one representative example), not a limitation
of this scraper. Terms and loan conditions (LTV, loan amount) differ bank to
bank, so these are NOT a strict apples-to-apples comparison — see the
`conditions` field on each result.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from phase2.bank_comparison.models import BankRate

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)
_CACHE_PATH = Path(__file__).parent / "cache.json"
_CACHE_MAX_AGE_DAYS = 30

# Every time we actually re-scrape (at most once a month), we append a
# snapshot here rather than overwriting — this builds our own small time
# series of real current rates, so a future historical-rate chart can mark
# "today" against 1967-2026 context instead of only showing the live cache.
_HISTORY_PATH = Path(__file__).parent / "history.jsonl"


def get_bank_rates(force_refresh: bool = False) -> tuple[list[BankRate], datetime]:
    """Returns (rates, scraped_at). Re-scrapes only if the cache is missing,
    unreadable, or older than CACHE_MAX_AGE_DAYS — once a month is plenty for
    numbers that barely move week to week."""
    cached = _read_cache()
    if not force_refresh and cached is not None:
        rates, scraped_at = cached
        if datetime.now(timezone.utc) - scraped_at < timedelta(days=_CACHE_MAX_AGE_DAYS):
            return rates, scraped_at

    rates = _scrape_all()
    scraped_at = datetime.now(timezone.utc)
    _write_cache(rates, scraped_at)
    _append_history(rates, scraped_at)
    return rates, scraped_at


def get_rate_history() -> list[tuple[datetime, list[BankRate]]]:
    """Every monthly snapshot ever scraped, oldest first. Used by the
    historical mortgage rate chart to mark real current rates against
    long-run context."""
    if not _HISTORY_PATH.exists():
        return []
    entries = []
    for line in _HISTORY_PATH.read_text().splitlines():
        if not line.strip():
            continue
        data = json.loads(line)
        entries.append((datetime.fromisoformat(data["scraped_at"]), [BankRate(**r) for r in data["rates"]]))
    return entries


def _scrape_all() -> list[BankRate]:
    scrapers = [_scrape_psd_nord, _scrape_commerzbank, _scrape_sparkasse_essen, _scrape_volksbank_ffm, _scrape_sskm]
    rates: list[BankRate] = []
    for scrape in scrapers:
        try:
            rates.extend(scrape())
        except Exception:
            continue  # one bank's page changing shouldn't break the other four
    return rates


def _fetch(url: str) -> str:
    response = httpx.get(url, headers={"User-Agent": _USER_AGENT}, timeout=15.0, follow_redirects=True)
    response.raise_for_status()
    return response.text.replace("\xad", "")  # strip soft hyphens some banks use for line-break hints


def _pct(raw: str) -> float:
    return float(raw.replace(",", ".")) / 100


def _scrape_psd_nord() -> list[BankRate]:
    url = "https://www.psd-nord.de/banking-service/services/aktuelle-konditionen.html"
    html = _fetch(url)
    pattern = re.compile(r"<tr><td>([\d]+(?:-\d+)? Jahre)</td><td><span>([\d,]+) %</span></td><td><span>([\d,]+) %</span></td></tr>")
    conditions = "min. €200,000 loan, 60% LTV (Verkehrswertauslauf), 2% initial Tilgung"
    return [
        BankRate(bank="PSD Bank Nord", term_label=term, sollzins=_pct(soll), effective_rate=_pct(eff),
                  conditions=conditions, source_url=url)
        for term, soll, eff in pattern.findall(html)
    ]


def _scrape_commerzbank() -> list[BankRate]:
    url = "https://www.commerzbank.de/privatkunden/immobilienkredite/baufinanzierung/"
    html = _fetch(url)
    match = re.search(
        r"Effektiver Jahreszins </b><b>([\d,]+)%</b><b> p\.a\., fester Sollzins </b><b>([\d,]+)%</b><b> p\.a\., "
        r"Laufzeit/Zinsbindung (\d+) Jahre, Nettodarlehensbetrag ([\d.]+)€",
        html,
    )
    if not match:
        return []
    eff, soll, term, loan_amount = match.groups()
    return [
        BankRate(
            bank="Commerzbank", term_label=f"{term} Jahre", sollzins=_pct(soll), effective_rate=_pct(eff),
            conditions=f"€{loan_amount} loan, ≤60% LTV, owner-occupied only, secured by Grundschuld",
            source_url=url,
        )
    ]


def _scrape_sparkasse_essen() -> list[BankRate]:
    url = "https://www.sparkasse-essen.de/de/home/privatkunden/kredite-und-finanzierungen/baufinanzierung.html"
    html = _fetch(url)
    match = re.search(
        r"Repräsentatives Beispiel: ([\d.,]+) Euro Nettodarlehensbetrag, (\d+) Jahre Sollzinsbindung, "
        r"([\d,]+) % p\.a\. gebundener Sollzins, ([\d,]+) % p\.a\. effektiver Jahreszins",
        html,
    )
    if not match:
        return []
    loan_amount, term, soll, eff = match.groups()
    return [
        BankRate(
            bank="Sparkasse Essen", term_label=f"{term} Jahre", sollzins=_pct(soll), effective_rate=_pct(eff),
            conditions=f"min. €{loan_amount} loan, secured by Grundschuld", source_url=url,
        )
    ]


def _scrape_volksbank_ffm() -> list[BankRate]:
    url = "https://www.frankfurter-volksbank.de/privatkunden/immobilie/baufinanzierung.html"
    html = _fetch(url)
    pattern = re.compile(r"<tr><td>(bis \d+ Jahre?)</td><td>([\d,]+)%</td><td>([\d,]+)%</td></tr>")
    conditions = "€300,000 loan, 2% initial Tilgung"
    return [
        BankRate(bank="Frankfurter Volksbank", term_label=term, sollzins=_pct(soll), effective_rate=_pct(eff),
                  conditions=conditions, source_url=url)
        for term, soll, eff in pattern.findall(html)
    ]


def _scrape_sskm() -> list[BankRate]:
    url = "https://www.sskm.de/de/home/privatkunden/kredite-und-finanzierungen/baufinanzierung.html"
    html = _fetch(url)
    match = re.search(
        r"Repräsentatives Beispiel: ([\d,]+)% effektiver Jahreszins bei ([\d.]+) Euro Nettodarlehensbetrag "
        r"und Grundschuldsicherung mit für (\d+) Jahre gebundenem Sollzins von ([\d,]+)% p\.a\.",
        html,
    )
    if not match:
        return []
    eff, loan_amount, term, soll = match.groups()
    return [
        BankRate(
            bank="Stadtsparkasse München", term_label=f"{term} Jahre", sollzins=_pct(soll), effective_rate=_pct(eff),
            conditions=f"€{loan_amount} loan, secured by Grundschuld", source_url=url,
        )
    ]


def _read_cache() -> tuple[list[BankRate], datetime] | None:
    if not _CACHE_PATH.exists():
        return None
    try:
        data = json.loads(_CACHE_PATH.read_text())
        rates = [BankRate(**r) for r in data["rates"]]
        scraped_at = datetime.fromisoformat(data["scraped_at"])
        return rates, scraped_at
    except (json.JSONDecodeError, KeyError, ValueError):
        return None


def _write_cache(rates: list[BankRate], scraped_at: datetime) -> None:
    _CACHE_PATH.write_text(
        json.dumps({"scraped_at": scraped_at.isoformat(), "rates": [r.model_dump() for r in rates]}, indent=2)
    )


def _append_history(rates: list[BankRate], scraped_at: datetime) -> None:
    line = json.dumps({"scraped_at": scraped_at.isoformat(), "rates": [r.model_dump() for r in rates]})
    with _HISTORY_PATH.open("a") as f:
        f.write(line + "\n")
