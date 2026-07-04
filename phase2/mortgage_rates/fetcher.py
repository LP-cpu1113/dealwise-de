"""Historical German mortgage rate data — Deutsche Bundesbank MFI-Zinsstatistik.

Real, official data from the Bundesbank's own SDMX API (BBIM1 dataflow,
"MFI interest rate statistics" / MFI-Zinsstatistik), effective interest
rates on new housing loans to households, by initial rate fixation period.

IMPORTANT — coverage limits, confirmed by direct API research, not assumed:
  - Data starts January 2003. The MFI-Zinsstatistik replaced the older
    Bundesbank-Zinsstatistik (1967-2003) that month; the two are only "very
    limitedly comparable" per Bundesbank's own documentation (nominal vs.
    effective rates, different survey methodology) and the pre-2003 series'
    API codes could not be located — so this only covers 2003-present, not
    the full 1967-2026 originally envisioned.
  - There is NO breakdown by 15/20/25/30-year fixation anywhere in German
    official statistics, at any point in history. The finest bands that
    exist are: up to 1 year, 1-5 years, 5-10 years, and over 10 years — the
    last one lumps every mortgage fixed for 11 to 30+ years together. This
    is a structural fact about how the data was collected, not a gap in
    this scraper.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from phase2.mortgage_rates.models import RatePoint

_CACHE_PATH = Path(__file__).parent / "cache.json"
_CACHE_MAX_AGE_DAYS = 30

# BBIM1 key skeleton: FREQ.AREA.REF_SEC.ITEM.MATURITY_ORIG.DATA_TYPE.AMOUNT_CAT.COUNT_SEC.CURRENCY.BUS_COV
# Only MATURITY_ORIG (5th segment) varies across bands — codes confirmed via
# the BBK_IRM data structure's codelist (CL_BBK_BS_MATURITY_ORIG).
_MATURITY_CODES = {
    "Variable / up to 1 year": "F",
    "1-5 years": "I",
    "5-10 years": "O",
    "Over 10 years": "P",
}
_KEY_TEMPLATE = "M.DE.B.A2C.{maturity}.R.A.2250.EUR.N"
_BASE_URL = "https://api.statistiken.bundesbank.de/rest/data/BBIM1"


def get_rate_history(force_refresh: bool = False) -> tuple[list[RatePoint], datetime]:
    """Returns (points, fetched_at). Re-fetches only if the cache is missing
    or older than CACHE_MAX_AGE_DAYS — the Bundesbank publishes this monthly,
    so daily re-fetching would gain nothing."""
    cached = _read_cache()
    if not force_refresh and cached is not None:
        points, fetched_at = cached
        if datetime.now(timezone.utc) - fetched_at < timedelta(days=_CACHE_MAX_AGE_DAYS):
            return points, fetched_at

    points = _fetch_all()
    fetched_at = datetime.now(timezone.utc)
    _write_cache(points, fetched_at)
    return points, fetched_at


def _fetch_all() -> list[RatePoint]:
    points: list[RatePoint] = []
    for term_band, maturity_code in _MATURITY_CODES.items():
        try:
            points.extend(_fetch_band(term_band, maturity_code))
        except Exception:
            continue  # one band failing shouldn't blank out the other three
    return points


def _fetch_band(term_band: str, maturity_code: str) -> list[RatePoint]:
    key = _KEY_TEMPLATE.format(maturity=maturity_code)
    response = httpx.get(f"{_BASE_URL}/{key}", params={"format": "csv", "lang": "en"}, timeout=20.0)
    response.raise_for_status()
    return _parse_csv(response.text, term_band)


def _parse_csv(csv_text: str, term_band: str) -> list[RatePoint]:
    points = []
    for line in csv_text.splitlines():
        cell = line.split(",")[0].strip('"')
        if len(cell) == 7 and cell[4] == "-":  # "YYYY-MM"
            _, value_str = line.split(",")[:2]
            try:
                value = float(value_str)
            except ValueError:
                continue
            year, month = int(cell[:4]), int(cell[5:7])
            points.append(RatePoint(month=date(year, month, 1), term_band=term_band, rate=value / 100))
    return points


def _read_cache() -> tuple[list[RatePoint], datetime] | None:
    if not _CACHE_PATH.exists():
        return None
    try:
        data = json.loads(_CACHE_PATH.read_text())
        points = [RatePoint(**p) for p in data["points"]]
        fetched_at = datetime.fromisoformat(data["fetched_at"])
        return points, fetched_at
    except (json.JSONDecodeError, KeyError, ValueError):
        return None


def _write_cache(points: list[RatePoint], fetched_at: datetime) -> None:
    _CACHE_PATH.write_text(
        json.dumps(
            {"fetched_at": fetched_at.isoformat(), "points": [p.model_dump(mode="json") for p in points]}, indent=2
        )
    )
