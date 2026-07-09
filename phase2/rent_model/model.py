"""Hedonic rent regression — predicts EUR/m² asking rent from a property's
own characteristics plus its Bundesland's known average, trained on real
Kleinanzeigen rental comps (data/training_data.csv, see
collect_training_data.py).

Why price-per-sqm as the target, not total price: it's what
scraping/rent_comps.py already multiplies by living_area_sqm downstream, and
it's the standard hedonic-pricing framing (features explain a price *rate*,
not a price that's mechanically dominated by size alone).

Why the Bundesland average is itself a feature, not one-hot Bundesland
dummies: with ~12-25 rows per region, 12 one-hot dummies would mostly fit
noise. Feeding in config.settings' own AVG_RENT_PER_SQM_BY_BUNDESLAND lets
the model learn a *correction* on top of a known regional anchor instead of
having to relearn regional price levels from a small sample.

Why an IQR outlier filter: the raw scrape has clear parsing/listing noise
(price/m² observed from 0.01 to 240 — a garage or storage listing, or a
mis-parsed price, isn't a comparable rental). Classic Tukey IQR bounds on
price-per-sqm remove these before fitting, not after — an unfiltered fit
would let a handful of broken rows dominate the loss.

distance_from_center_km is real (Luftlinie from Alexanderplatz, looked up,
not guessed) for Berlin's 5 collected districts — a single postal code per
city can't capture intra-city variation, and Berlin's is large enough that
a central Bezirk and an outer one differ like two different cities. Every
other city in the training set has only one postal code, so this feature is
0 (its own single reference point) for all of them; it can't inform
intra-city variation there. At *prediction* time, an arbitrary listing's
ListingData has no district/coordinates field, so distance is unknown and
defaults to 0 too — this feature currently helps the model fit Berlin's
training signal better, but doesn't make district-aware predictions for a
new listing without a geocoding step this app doesn't have yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, VotingRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split
from xgboost import XGBRegressor

from config.settings import AVG_RENT_PER_SQM_BY_BUNDESLAND, BERLIN_NEUBAU_RENT_PER_SQM
from core.models import ListingData

_DATA_PATH = Path(__file__).parent / "data" / "training_data.csv"
_FEATURES = [
    "area_sqm", "rooms", "is_altbau", "is_neubau", "bundesland_avg_rent_per_sqm",
    "distance_from_center_km", "has_balcony", "has_fitted_kitchen",
]


@dataclass
class ModelEvaluation:
    model_name: str
    r2: float
    mae: float
    rmse: float
    n_train: int
    n_test: int


@dataclass
class TrainedRentModel:
    linear_model: LinearRegression
    forest_model: RandomForestRegressor
    voting_model: VotingRegressor
    linear_eval: ModelEvaluation
    forest_eval: ModelEvaluation
    voting_eval: ModelEvaluation
    n_removed_as_outliers: int
    coefficients: dict[str, float]
    test_actual: np.ndarray
    test_predicted_linear: np.ndarray
    calibration_ratios: dict[tuple[str, str | None], float]  # (bundesland, era) -> ratio, see _compute_calibration_ratios

    @property
    def best_eval(self) -> ModelEvaluation:
        return max([self.linear_eval, self.forest_eval, self.voting_eval], key=lambda e: e.r2)


def _load_and_clean() -> pd.DataFrame:
    df = pd.read_csv(_DATA_PATH)
    # The same real listing can appear in multiple locations' scrapes when
    # Kleinanzeigen's search radius overlaps two nearby postal codes --
    # left in, a duplicate could land in both the train and test split,
    # leaking test-set information (the model would have already "seen"
    # that exact listing during training). raw_text is the reliable
    # de-dup key (price+area alone can coincide by chance on common
    # round numbers; the full scraped text can't).
    df = df.drop_duplicates(subset="raw_text")
    # WBS-restricted (Wohnberechtigungsschein) / geförderter Wohnungsbau
    # listings are legally rent-capped social housing, not free-market rent
    # — mixing them in understates price_per_sqm, same reasoning as the
    # vermietet/furnished exclusions in scraping/rent_comps.py's live-scrape
    # filter (this list is separate, not shared, to avoid a circular import:
    # rent_comps.py already imports predict_rent_per_sqm from this module).
    # Found via a real example: a small Neubau unit's predicted rent looked
    # too low, and 14/4358 rows (2/177 Neubau-tagged) turned out to mention
    # this — small overall impact, but real and worth excluding on principle.
    _wbs_mask = df["raw_text"].fillna("").str.lower().str.contains(
        "wbs|wohnberechtigungsschein|sozialwohnung|gefördert|förderung", regex=True
    )
    df = df[~_wbs_mask]
    df["era"] = df["era"].fillna("")
    df["is_altbau"] = (df["era"] == "altbau").astype(int)
    df["is_neubau"] = (df["era"] == "neubau").astype(int)
    df["bundesland_avg_rent_per_sqm"] = df["bundesland"].map(AVG_RENT_PER_SQM_BY_BUNDESLAND).fillna(
        AVG_RENT_PER_SQM_BY_BUNDESLAND["default"]
    )
    # has_balcony/has_fitted_kitchen are None when the (short, card-level)
    # text simply didn't mention it — not confirmed absent. Treated as 0
    # here (not 1) since "mentioned" is the only confident signal this
    # keyword search gives; a real absence-vs-unknown split would need
    # richer text than the search card provides.
    df["has_balcony"] = (df["has_balcony"] == True).astype(int)  # noqa: E712
    df["has_fitted_kitchen"] = (df["has_fitted_kitchen"] == True).astype(int)  # noqa: E712
    # Sanity bounds on the RAW features themselves, not just the derived
    # price_per_sqm below -- found real parsing garbage (area_sqm up to
    # 12,345 m², rooms up to 1,234, one row with area_sqm == rooms == 1234,
    # an unmistakable regex artifact) that the price_per_sqm-only IQR
    # filter didn't catch, because an inflated area paired with a
    # proportionally large price can still produce a normal-looking
    # price_per_sqm, hiding the garbage in the features a model actually
    # sees. Bounds are generously wide for real German residential units,
    # not tuned to this dataset.
    df = df[(df["area_sqm"] >= 10) & (df["area_sqm"] <= 500) & (df["rooms"].between(1, 10) | df["rooms"].isna())]

    df["price_per_sqm"] = df["price"] / df["area_sqm"]

    q1, q3 = df["price_per_sqm"].quantile([0.25, 0.75])
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return df[(df["price_per_sqm"] >= lower) & (df["price_per_sqm"] <= upper)].copy()


_CALIBRATION_RATIO_BOUNDS = (0.7, 1.8)  # clip against a single noisy/thin region swinging wildly
_MIN_ROWS_FOR_CALIBRATION = 50  # below this, a Bundesland-level ratio isn't trusted (falls back to 1.0)
_MIN_ROWS_FOR_ERA_CALIBRATION = 30  # a finer (Bundesland, era) cell needs its own, separate minimum

# Known-thin (Bundesland, era) cells with a real, sourced external anchor
# instead of either (a) a self-calibrated ratio from too few rows, or (b)
# silently falling back to the coarser Bundesland-only ratio, which blends
# in eras that may have a genuinely different bias (see model.py commit
# history 2026-07-09: Berlin's own "neither Alt- nor Neubau" cell, n=230,
# and Altbau, n=20, sit close to their own real training averages — the
# gap vs. the external benchmark is NOT uniform across eras within a
# Bundesland, so a thin era cell shouldn't just inherit the blended ratio).
_ERA_BENCHMARK_OVERRIDES: dict[tuple[str, str], float] = {
    ("Berlin", "neubau"): BERLIN_NEUBAU_RENT_PER_SQM,
}


def _compute_calibration_ratios(
    cleaned: pd.DataFrame, model, features: list[str]
) -> dict[tuple[str, str | None], float]:
    """Correction factor keyed by (Bundesland, era) — era is "neubau",
    "altbau", or None (neither) — real_benchmark / model's own average
    predicted price_per_sqm across its own training rows for that cell.
    Falls back from finest to coarsest as data allows:
      1. A sourced external benchmark for known-thin cells (_ERA_BENCHMARK_OVERRIDES).
      2. A self-calibrated (Bundesland, era) ratio, if that cell has >= _MIN_ROWS_FOR_ERA_CALIBRATION rows.
      3. A self-calibrated Bundesland-only ratio (all eras pooled), if that has >= _MIN_ROWS_FOR_CALIBRATION rows.
      (No entry at all means predict_rent_per_sqm applies no correction, i.e. ratio 1.0.)

    Why calibration exists at all: the whole training set is scraped only
    from platforms DealWise is legally allowed to use (Kleinanzeigen,
    immobilien.de, Quoka.de) — none of which is Germany's dominant rental
    platform (ImmoScout24/Immowelt, both AGB-blocked, see
    config.settings.MANUAL_ONLY_SOURCES). Real example that surfaced this: a
    small, 2017-built Berlin listing's model-predicted rent looked
    implausibly low compared to real, live ImmoScout24 asking prices the
    user checked manually. The bias also isn't uniform across Bundesländer
    (Berlin/Hamburg needed a real ~1.3-1.4x correction; Bayern/NRW needed
    none) — hence per-Bundesland, and now per-era within it, rather than one
    global multiplier. Bounded and gated on minimum sample sizes so a
    thin/noisy cell can't produce a wild correction.
    """
    # One batch predict for the whole cleaned set, not one call per cell —
    # the naive per-region loop measured ~200s for the full test suite (was
    # ~17s before calibration), since train() runs many times across tests
    # and each Random Forest/XGBoost .predict() call has real fixed
    # overhead beyond the per-row cost.
    all_preds = pd.Series(model.predict(cleaned[features]), index=cleaned.index)
    lo, hi = _CALIBRATION_RATIO_BOUNDS

    def _ratio_for(mask: pd.Series, real_benchmark: float, min_rows: int) -> float | None:
        if mask.sum() < min_rows:
            return None
        model_avg = float(all_preds[mask].mean())
        if model_avg <= 0:
            return None
        return max(lo, min(hi, real_benchmark / model_avg))

    ratios: dict[tuple[str, str | None], float] = {}
    for bundesland, real_benchmark in AVG_RENT_PER_SQM_BY_BUNDESLAND.items():
        if bundesland == "default":
            continue
        bl_mask = cleaned["bundesland"] == bundesland

        bundesland_ratio = _ratio_for(bl_mask, real_benchmark, _MIN_ROWS_FOR_CALIBRATION)
        if bundesland_ratio is not None:
            ratios[(bundesland, None)] = bundesland_ratio

        for era, era_col in [("neubau", "is_neubau"), ("altbau", "is_altbau")]:
            era_mask = bl_mask & (cleaned[era_col] == 1)
            override_benchmark = _ERA_BENCHMARK_OVERRIDES.get((bundesland, era))
            # An override still needs at least one row to compute the
            # model's own average for that cell (the ratio's denominator) —
            # but doesn't need _MIN_ROWS_FOR_ERA_CALIBRATION, since the
            # numerator is a real sourced figure, not self-calibrated from
            # this same thin sample.
            era_ratio = _ratio_for(
                era_mask,
                override_benchmark if override_benchmark is not None else real_benchmark,
                1 if override_benchmark is not None else _MIN_ROWS_FOR_ERA_CALIBRATION,
            )
            if era_ratio is not None:
                ratios[(bundesland, era)] = era_ratio

    return ratios


def train() -> TrainedRentModel:
    raw = pd.read_csv(_DATA_PATH)
    cleaned = _load_and_clean()
    n_removed = len(raw) - len(cleaned)

    X = cleaned[_FEATURES]
    y = cleaned["price_per_sqm"]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    linear = LinearRegression().fit(X_train, y_train)
    # max_depth=8/min_samples_leaf=10/max_features=0.5 found via manual
    # search around GridSearchCV's raw CV-R²-best point (n_estimators=300,
    # max_depth=8, min_samples_leaf=1 -- CV R²=0.267, but train/test gap
    # 0.102, real overfitting). This config gives up very little CV R²
    # (0.257) for a much smaller train/test gap (0.026) -- min_samples_leaf
    # and max_features (regularization knobs GridSearchCV's grid didn't
    # explore together) matter more here than raw depth once duplicates
    # are removed from the training data (see _load_and_clean).
    forest = RandomForestRegressor(
        n_estimators=300, max_depth=8, min_samples_leaf=10, max_features=0.5, random_state=42, n_jobs=-1
    ).fit(X_train, y_train)
    xgb = XGBRegressor(n_estimators=300, max_depth=5, learning_rate=0.05, random_state=42, n_jobs=-1)
    # Plain averaging (VotingRegressor), not a stacking meta-learner: tried
    # StackingRegressor(linear+forest) and (forest+xgb) both — stacking
    # underperformed the better single model both times (diluted by the
    # weaker one, or no better than the stronger one alone), while simply
    # averaging forest+xgb (two comparably-strong, differently-biased
    # models) beat every single model tried, cross-validated (5-fold CV
    # R²: forest 0.263, xgb 0.273, voting 0.283).
    voting = VotingRegressor(estimators=[("forest", forest), ("xgb", xgb)], n_jobs=2).fit(X_train, y_train)

    linear_pred = linear.predict(X_test)
    forest_pred = forest.predict(X_test)
    voting_pred = voting.predict(X_test)

    linear_eval = ModelEvaluation(
        model_name="Linear Regression",
        r2=r2_score(y_test, linear_pred),
        mae=mean_absolute_error(y_test, linear_pred),
        rmse=root_mean_squared_error(y_test, linear_pred),
        n_train=len(X_train),
        n_test=len(X_test),
    )
    forest_eval = ModelEvaluation(
        model_name="Random Forest",
        r2=r2_score(y_test, forest_pred),
        mae=mean_absolute_error(y_test, forest_pred),
        rmse=root_mean_squared_error(y_test, forest_pred),
        n_train=len(X_train),
        n_test=len(X_test),
    )
    voting_eval = ModelEvaluation(
        model_name="Voting (Forest + XGBoost)",
        r2=r2_score(y_test, voting_pred),
        mae=mean_absolute_error(y_test, voting_pred),
        rmse=root_mean_squared_error(y_test, voting_pred),
        n_train=len(X_train),
        n_test=len(X_test),
    )

    coefficients = dict(zip(_FEATURES, linear.coef_))

    best_model = max(
        [(linear_eval, linear), (forest_eval, forest), (voting_eval, voting)],
        key=lambda pair: pair[0].r2,
    )[1]
    calibration_ratios = _compute_calibration_ratios(cleaned, best_model, _FEATURES)

    return TrainedRentModel(
        linear_model=linear,
        forest_model=forest,
        voting_model=voting,
        linear_eval=linear_eval,
        forest_eval=forest_eval,
        voting_eval=voting_eval,
        n_removed_as_outliers=n_removed,
        coefficients=coefficients,
        test_actual=y_test.to_numpy(),
        test_predicted_linear=linear_pred,
        calibration_ratios=calibration_ratios,
    )


def predict_rent_per_sqm(listing: ListingData, trained: TrainedRentModel | None = None) -> float | None:
    """EUR/m² prediction for a listing, using whichever of Linear/Forest/
    Voting(Forest+XGBoost) has the best test-set R² at call time (see
    TrainedRentModel.best_eval). Returns None if living_area_sqm is
    unknown — there's nothing to predict a rate for."""
    if listing.living_area_sqm is None:
        return None
    if trained is None:
        trained = train()

    era = _era_from_year(listing.year_built)
    bundesland_avg = AVG_RENT_PER_SQM_BY_BUNDESLAND.get(
        listing.bundesland or "", AVG_RENT_PER_SQM_BY_BUNDESLAND["default"]
    )
    features = pd.DataFrame(
        [
            {
                "area_sqm": listing.living_area_sqm,
                "rooms": listing.rooms or 2.0,
                "is_altbau": 1 if era == "altbau" else 0,
                "is_neubau": 1 if era == "neubau" else 0,
                "bundesland_avg_rent_per_sqm": bundesland_avg,
                # Unknown at prediction time — ListingData has no district/
                # coordinates field. See module docstring.
                "distance_from_center_km": 0.0,
                "has_balcony": 1 if listing.has_balcony else 0,
                "has_fitted_kitchen": 1 if listing.has_fitted_kitchen else 0,
            }
        ]
    )
    best_name = trained.best_eval.model_name
    model = {
        "Linear Regression": trained.linear_model,
        "Random Forest": trained.forest_model,
        "Voting (Forest + XGBoost)": trained.voting_model,
    }[best_name]
    raw_prediction = float(model.predict(features)[0])
    # See _compute_calibration_ratios: the training data only comes from
    # platforms DealWise can legally scrape, none of which is Germany's
    # dominant rental platform — this corrects the model's own systematic
    # gap against a real, independent benchmark. Tries the finest cell
    # first (this Bundesland + this era), falls back to the Bundesland
    # overall (all eras pooled), then 1.0 (no correction) if neither cell
    # had enough training rows to trust.
    bundesland = listing.bundesland or ""
    calibration = trained.calibration_ratios.get(
        (bundesland, era), trained.calibration_ratios.get((bundesland, None), 1.0)
    )
    return max(raw_prediction * calibration, 0.0)


def _era_from_year(year_built: int | None) -> str | None:
    if year_built is None:
        return None
    if year_built < 1949:
        return "altbau"
    if year_built >= 2010:
        return "neubau"
    return None
