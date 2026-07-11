"""Real (Haversine) distance from a postal code to its own city's center —
used both to fill distance_from_center_km for training data collection AND
(as of 2026-07-09) at live prediction time in
phase2/rent_model/model.py:predict_rent_per_sqm, which previously hardcoded
0.0 for every single prediction regardless of the listing's real location —
a real bug found manually (a 62m² Berlin-Rudow listing, ~13km from
Alexanderplatz, was predicted as if it were exactly at the city center; the
model is genuinely sensitive to this feature, ~1356€/mo at distance=0 vs.
~1010€/mo at distance=15km for the same listing otherwise).

Data source: WZBSocialScienceCenter/plz_geocoord (github.com/WZBSocialScienceCenter/plz_geocoord),
a free, public dataset of every German postal code's geographic centroid —
cached locally at data/plz_geocoord.csv.

Only computed for a postal code belonging to a Bundesland in
SAME_CITY_GROUPS (Berlin, Hamburg — the only Bundesländer in this app
represented by several postal codes of the SAME city, see
collect_training_data.py's _LOCATIONS) — there's no meaningful "distance"
between two different, unrelated cities (e.g. München vs. Nürnberg), so any
other Bundesland is 0.0 (it's its own reference point). Any postal code in
the geocoord dataset works now, not just the small hand-picked list of
training-data collection points — that list was only ever "which locations
we bothered to scrape for training data," not a completeness claim about
which real Berlin/Hamburg postal codes exist.

Known limitation (verified against Berlin's own hand-researched, real
Luftlinie-from-Alexanderplatz distances before trusting this for new
cities): a postal code's own geographic centroid is an imperfect stand-in
for a city-center landmark — large/irregularly-shaped postal code areas can
be off by several km and, in one checked case (Charlottenburg), even
mis-rank relative to a closer district. Treat this as a reasonable, honestly
computed approximation, not landmark-precise.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

_GEOCOORD_PATH = Path(__file__).parent / "data" / "plz_geocoord.csv"

# Only Berlin and Hamburg currently have more than one postal code
# representing the SAME city — every other Bundesland entry in
# collect_training_data.py's _LOCATIONS is its own separate, standalone
# city, so it gets 0.0 rather than being compared to some other city.
# "center" is the reference postal code (Berlin: 10115 Mitte, home to
# Alexanderplatz); ANY other postal code of that same Bundesland is a valid
# comparison point (see module docstring — no allowlist restriction).
SAME_CITY_GROUPS: dict[str, dict[str, object]] = {
    "Berlin": {"center": "10115"},
    "Hamburg": {"center": "20095"},
}


def _load_geocoord() -> pd.DataFrame:
    geo = pd.read_csv(_GEOCOORD_PATH, names=["plz", "lat", "lng"], header=0)
    geo["plz"] = geo["plz"].astype(str).str.zfill(5)
    return geo.set_index("plz")


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = np.radians(lat2 - lat1)
    dl = np.radians(lng2 - lng1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return float(2 * r * np.arcsin(np.sqrt(a)))


def distance_from_city_center_km(plz: str | None, bundesland: str | None) -> float:
    """0.0 unless `bundesland` is a SAME_CITY_GROUPS entry (Berlin or
    Hamburg specifically — see module docstring) and `plz` has a real
    geocoord entry — then the real Haversine distance to that city's own
    center postal code. `plz` doesn't need to be from any hand-picked list;
    any real postal code of that Bundesland works."""
    if not plz or bundesland not in SAME_CITY_GROUPS:
        return 0.0
    plz = str(plz).zfill(5)
    center_plz = SAME_CITY_GROUPS[bundesland]["center"]
    if plz == center_plz:
        return 0.0

    geo = _load_geocoord()
    if plz not in geo.index or center_plz not in geo.index:
        return 0.0
    c = geo.loc[center_plz]
    p = geo.loc[plz]
    return round(_haversine_km(c["lat"], c["lng"], p["lat"], p["lng"]), 2)
