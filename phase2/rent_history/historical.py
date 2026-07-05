"""Historical Berlin rent trend, 2000-2017 — Mietspiegelmiete (average net
cold rent, EUR/m2), published by the Senate Department for Urban
Development (SenStadtWohn), compiled from institutes GEWOS, A&K and F+B.

Source: Berliner Mietspiegel 2019 broschure, p.3 ("Wie hat sich der
prozentuale Anstieg der durchschnittlichen Mietspiegelmiete seit 2000
... verändert?"). Read directly from the source PDF, not summarized.
Points are ~2 years apart (the Mietspiegel's own publication cadence),
except 2000-2003, which is 3 years.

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
    2000: 4.24, 2003: 4.49, 2005: 4.75, 2007: 4.83,
    2009: 5.21, 2011: 5.54, 2013: 5.84, 2015: 6.39, 2017: 6.72,
}


def get_berlin_history() -> list[RentHistoryPoint]:
    """One point per Mietspiegel edition, 2000-2017, sorted by year."""
    return [
        RentHistoryPoint(year=year, eur_per_sqm=rate)
        for year, rate in sorted(BERLIN_MIETSPIEGEL_EUR_PER_SQM.items())
    ]
