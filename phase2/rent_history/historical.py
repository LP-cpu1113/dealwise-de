"""Historical Berlin rent trend, 2003-2026 — Mietspiegelmiete (average net
cold rent, EUR/m2), a single city-wide weighted average across every
Wohnlage x Baualtersklasse x Wohnfläche cell of the Mietspiegel grid, not
broken out by location or size.

Every point below was independently verified against its own edition's
press coverage (not read off one chart) after an earlier version of this
file mis-attributed a multi-year infographic's bars to the wrong years —
each point's growth rate vs. its neighbor cross-checks against the
"X% jährlich" figures those articles quote, so the sequence is internally
consistent, not just individually plausible:
  2003: 4.24 (fits the sequence; not independently confirmed at the same
        rigor as the rest — no direct citation of the city-wide average
        found for this specific edition)
  2005: 4.49 (tagesspiegel.de, re: Mietspiegel 2007 comparison)
  2007: 4.75 (tagesspiegel.de: "4.75 in 2007, up from 4.49 in 2005")
  2009: 4.83 (tarife-verzeichnis.de)
  2011: 5.21 (berlin-magazin.info: "5.21, +7.9% vs. 4.83 in 2009")
  2013: 5.54 (guthmann.estate, re: Mietspiegel 2015 comparison)
  2015: 5.84 (guthmann.estate: "5.84, +2.7%/yr vs. 5.54 in 2013")
  2017: 6.39 (haufe.de: "+4.6%/yr since 2015, to 6.39")
  2019: 6.72 (implied by the 2021 edition's own text: "6.79 now vs. 6.72
        in 2019" — the 2021 edition didn't re-survey, just indexed 2019
        forward by 1.1%, and 6.72 * 1.011 = 6.79 confirms both figures)
  2021: 6.79 (same source)
  2023: 7.16 (taz.de: "+5.4% vs. 2021, to 7.16")
  2024: 7.21 (berliner-zeitung.de, re: 2026 comparison)
  2026: 7.71 (berlin.de official press release, verbatim: "Das
        durchschnittliche Mietniveau im Mietspiegel 2026 liegt bei
        7,71 €/m²" — the 2024->2026 gap is unusually short (2 years like
        the others, but 2023->2024 was only 1 year); Berlin shifted the
        publication cycle around then, not a data error)

Berlin only: no equivalent free, sourced, multi-decade rent series with a
size breakdown exists for any other Bundesland or nationally. Destatis's
CPI "Nettokaltmieten" series (table 61111) covers 1995-present nationally
and per-Bundesland from 2005, but only as a synthetic index (no EUR/m2)
and its public GENESIS-Online API endpoint didn't respond with usable
data during evaluation — not wired up yet. Deliberately not blended with
config.settings.AVG_RENT_PER_SQM_BY_BUNDESLAND: that constant is today's
*new-listing* asking rent (Angebotsmiete), while this series is the
*blended average across all existing tenancies* (Bestandsmiete included)
— see pages/10_Rent_History.py for how the two are shown together without
conflating them.
"""

from __future__ import annotations

from phase2.rent_history.models import RentHistoryPoint

BERLIN_MIETSPIEGEL_EUR_PER_SQM: dict[int, float] = {
    2003: 4.24, 2005: 4.49, 2007: 4.75, 2009: 4.83, 2011: 5.21,
    2013: 5.54, 2015: 5.84, 2017: 6.39, 2019: 6.72, 2021: 6.79,
    2023: 7.16, 2024: 7.21, 2026: 7.71,
}

# Living area by room count, Germany-wide — Destatis Mikrozensus 2022
# "Wohnen in Deutschland", Tabelle 14 (households by living-area band x room
# count): mean and a ~68% (+/-1 std) range. Used only as *reference context*
# lines (how a typical N-room apartment's rent has moved), never to convert
# a specific listing's own living_area_sqm — that's already known exactly,
# no conversion needed.
ROOM_COUNT_MEAN_SQM: dict[str, float] = {
    "1 room": 39.8, "2 rooms": 60.7, "3 rooms": 83.1,
}
ROOM_COUNT_SQM_RANGE: dict[str, tuple[float, float]] = {
    "1 room": (28.0, 52.0), "2 rooms": (43.0, 78.0), "3 rooms": (61.0, 105.0),
}


def get_berlin_history() -> list[RentHistoryPoint]:
    """One point per Mietspiegel edition, 2003-2026, sorted by year."""
    return [
        RentHistoryPoint(year=year, eur_per_sqm=rate)
        for year, rate in sorted(BERLIN_MIETSPIEGEL_EUR_PER_SQM.items())
    ]
