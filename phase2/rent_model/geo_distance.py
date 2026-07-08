"""Real (Haversine) distance from a postal code to its own city's center —
used to fill distance_from_center_km for training data collection.

Data source: WZBSocialScienceCenter/plz_geocoord (github.com/WZBSocialScienceCenter/plz_geocoord),
a free, public dataset of every German postal code's geographic centroid —
cached locally at data/plz_geocoord.csv.

Only computed for postal codes that are genuinely districts of the SAME
city (SAME_CITY_GROUPS below) — there's no meaningful "distance" between
two different, unrelated cities (e.g. München vs. Nürnberg), so any postal
code not listed in a group is 0.0 (it's its own reference point).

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
SAME_CITY_GROUPS: dict[str, dict[str, object]] = {
    "Berlin": {"center": "10115", "members": [
        "10115", "10405", "12043", "10585", "12679",
        "10247", "13597", "12165", "12101", "12435", "10315", "13403",
        "10439", "10785", "13581", "12623", "13439",
    ]},
    "Hamburg": {"center": "20095", "members": [
        "20095", "21073", "22765", "22525", "22457", "22417", "22769", "21149",
    ]},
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


def distance_from_city_center_km(plz: str) -> float:
    """0.0 unless `plz` is a member of a SAME_CITY_GROUPS entry (i.e. a real
    district of Berlin or Hamburg specifically) — then the real Haversine
    distance to that city's own center postal code."""
    plz = str(plz).zfill(5)
    center_plz = None
    for group in SAME_CITY_GROUPS.values():
        if plz in group["members"]:
            center_plz = group["center"]
            break
    if center_plz is None or center_plz == plz:
        return 0.0

    geo = _load_geocoord()
    if plz not in geo.index or center_plz not in geo.index:
        return 0.0
    c = geo.loc[center_plz]
    p = geo.loc[plz]
    return round(_haversine_km(c["lat"], c["lng"], p["lat"], p["lng"]), 2)
