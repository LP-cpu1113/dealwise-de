"""K-means clustering of scraped rental locations (postal codes) by their
rent characteristics — an unsupervised, descriptive companion to model.py's
supervised rent regression. Answers "which regions behave like which other
regions?" rather than "what will this specific listing rent for?".

Each of the ~250 collected postal codes becomes one row (aggregated over its
~5-27 scraped listings), described by its average price/m², typical unit
size, age-mix, and amenity rates. K is chosen automatically via silhouette
score rather than fixed, since there's no a-priori "right" number of German
rental-market segments.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from phase2.rent_model.model import _load_and_clean

_AGG_FEATURES = [
    "avg_price_per_sqm", "avg_area_sqm", "avg_rooms",
    "pct_altbau", "pct_neubau", "pct_balcony", "pct_fitted_kitchen",
]
_MIN_LISTINGS_PER_PLZ = 5  # below this, per-PLZ averages are too noisy to cluster on
_K_RANGE = range(2, 9)


@dataclass
class RegionCluster:
    cluster_id: int
    n_locations: int
    n_listings: int
    avg_price_per_sqm: float
    avg_area_sqm: float
    pct_altbau: float
    pct_balcony: float
    top_bundeslaender: list[str]


@dataclass
class RegionClusteringResult:
    k: int
    silhouette: float
    locations: pd.DataFrame  # one row per plz: plz, bundesland, cluster, *_AGG_FEATURES
    clusters: list[RegionCluster]


def _aggregate_by_plz() -> pd.DataFrame:
    df = _load_and_clean()
    grouped = df.groupby("plz").agg(
        bundesland=("bundesland", "first"),
        n_listings=("price_per_sqm", "size"),
        avg_price_per_sqm=("price_per_sqm", "mean"),
        avg_area_sqm=("area_sqm", "mean"),
        avg_rooms=("rooms", "mean"),
        pct_altbau=("is_altbau", "mean"),
        pct_neubau=("is_neubau", "mean"),
        pct_balcony=("has_balcony", "mean"),
        pct_fitted_kitchen=("has_fitted_kitchen", "mean"),
    ).reset_index()
    return grouped[grouped["n_listings"] >= _MIN_LISTINGS_PER_PLZ].copy()


def cluster_regions() -> RegionClusteringResult:
    locations = _aggregate_by_plz()
    X = StandardScaler().fit_transform(locations[_AGG_FEATURES])

    best_k, best_labels, best_score = None, None, -1.0
    for k in _K_RANGE:
        if k >= len(locations):
            break
        labels = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(X)
        score = silhouette_score(X, labels)
        if score > best_score:
            best_k, best_labels, best_score = k, labels, score

    locations["cluster"] = best_labels

    clusters = []
    for cluster_id in sorted(locations["cluster"].unique()):
        rows = locations[locations["cluster"] == cluster_id]
        clusters.append(RegionCluster(
            cluster_id=int(cluster_id),
            n_locations=len(rows),
            n_listings=int(rows["n_listings"].sum()),
            avg_price_per_sqm=float(rows["avg_price_per_sqm"].mean()),
            avg_area_sqm=float(rows["avg_area_sqm"].mean()),
            pct_altbau=float(rows["pct_altbau"].mean()),
            pct_balcony=float(rows["pct_balcony"].mean()),
            top_bundeslaender=rows["bundesland"].value_counts().head(3).index.tolist(),
        ))
    clusters.sort(key=lambda c: -c.avg_price_per_sqm)

    return RegionClusteringResult(k=best_k, silhouette=best_score, locations=locations, clusters=clusters)
