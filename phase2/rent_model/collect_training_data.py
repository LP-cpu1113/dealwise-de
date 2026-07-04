"""One-off script to build phase2/rent_model/data/training_data.csv from
real, current Kleinanzeigen rental listings across a spread of German
cities/Bundesländer — the training set for the hedonic rent regression
(model.py). Not run automatically; rerun manually to refresh the dataset:

    python -m phase2.rent_model.collect_training_data
"""

from __future__ import annotations

import csv
import time
from pathlib import Path

from scraping.rent_comps import fetch_raw_comps

# One city per Bundesland where feasible, matching config.settings'
# AVG_RENT_PER_SQM_BY_BUNDESLAND regions — spread across price tiers from
# expensive (Munich, Hamburg) to cheap (Sachsen-Anhalt) so the model sees
# real variation, not just one market.
#
# Berlin gets 5 districts instead of 1: a single postal code can't capture
# intra-city variation, and Berlin's is large (a Bezirk near the center vs.
# one at the edge can differ as much as two different cities). Distances
# are real straight-line (Luftlinie) km from Alexanderplatz, looked up
# directly, not guessed.
_LOCATIONS = [
    ("10115", "Berlin", 1.0),    # Mitte
    ("10405", "Berlin", 2.0),    # Prenzlauer Berg
    ("12043", "Berlin", 5.0),    # Neukölln
    ("10585", "Berlin", 9.0),    # Charlottenburg
    ("12679", "Berlin", 11.0),   # Marzahn
    ("80331", "Bayern", 0.0),
    ("20095", "Hamburg", 0.0),
    ("50667", "NRW", 0.0),
    ("60311", "Hessen", 0.0),
    ("70173", "Baden-Württemberg", 0.0),
    ("04109", "Sachsen", 0.0),
    ("30159", "Niedersachsen", 0.0),
    ("28195", "Bremen", 0.0),
    ("24103", "Schleswig-Holstein", 0.0),
    ("55116", "Rheinland-Pfalz", 0.0),
    ("06108", "Sachsen-Anhalt", 0.0),
]

_OUTPUT_PATH = Path(__file__).parent / "data" / "training_data.csv"


def collect() -> None:
    rows = []
    for plz, bundesland, distance_km in _LOCATIONS:
        print(f"Scraping {plz} ({bundesland}, {distance_km}km from center)...")
        comps = fetch_raw_comps(plz)
        if comps is None:
            print("  failed, skipping")
            continue
        print(f"  {len(comps)} raw listings")
        for price, area, rooms, era in comps:
            if area <= 0:
                continue
            rows.append(
                {
                    "plz": plz,
                    "bundesland": bundesland,
                    "distance_from_center_km": distance_km,
                    "price": price,
                    "area_sqm": area,
                    "rooms": rooms if rooms is not None else "",
                    "era": era if era is not None else "",
                }
            )
        time.sleep(2)  # respectful gap between requests, same spirit as bank_comparison's scraper

    _OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _OUTPUT_PATH.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["plz", "bundesland", "distance_from_center_km", "price", "area_sqm", "rooms", "era"]
        )
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {_OUTPUT_PATH}")


if __name__ == "__main__":
    collect()
