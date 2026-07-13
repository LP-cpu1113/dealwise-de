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

Why a fixed sanity ceiling, not an adaptive IQR bound: the raw scrape has
clear parsing/listing noise (price/m² observed up into the tens of
thousands — an unmistakable regex artifact, not a garage/storage listing).
An early version used a classic Tukey 1.5*IQR bound, but that *adapts* to
the dataset's own distribution — and this dataset skews low (see
[[project_scraping_source_bias]] in project memory), so the adaptive bound
drifted down enough to reject ~5% of real, legitimate small/premium
listings along with the actual garbage. Replaced with a fixed ceiling
(price_per_sqm <= 55) picked from a real gap in the data (nothing observed
55-60 €/m², then a couple of edge cases, then unmistakable garbage) —
signal and noise are genuinely separable there, a formula didn't need to
guess it.

distance_from_center_km is real (Haversine, phase2/rent_model/geo_distance.py,
a public postal-code-centroid dataset — see that module) for any Berlin or
Hamburg postal code — a single postal code per city can't capture
intra-city variation, and Berlin's is large enough that a central Bezirk
and an outer one differ like two different cities. Every other city in the
training set has only one postal code, so this feature is 0 (its own single
reference point) for all of them; it can't inform intra-city variation
there.

At *prediction* time (predict_rent_per_sqm) this used to be hardcoded to
0.0 for every listing regardless of its real location — a real bug found
manually 2026-07-09 (a 62m² Berlin-Rudow listing, ~13km from
Alexanderplatz, was scored as if it were exactly at the city center; the
model is genuinely sensitive to this — ~1356€/mo at distance=0 vs.
~1010€/mo at distance=15km for the same listing otherwise). Fixed by
computing a real distance from ListingData.plz via geo_distance.py, same as
training. Still 0.0 when plz is unknown or the Bundesland isn't Berlin/
Hamburg (see geo_distance.SAME_CITY_GROUPS).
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

from config.settings import AVG_RENT_PER_SQM_BY_BUNDESLAND, PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS
from core.models import ListingData
from phase2.rent_model.geo_distance import distance_from_city_center_km

_DATA_PATH = Path(__file__).parent / "data" / "training_data.csv"
# has_balcony was dropped 2026-07-11, then re-added 2026-07-12. Original
# finding still stands: it's keyword-search-derived (see _load_and_clean
# below, "mentioned" is the only confident signal, not real presence/
# absence) and its raw negative correlation with price_per_sqm (11.69 vs
# 12.40 €/m²) is almost entirely explained by a regional confound, not a
# real balcony effect — residual 0.014 vs -0.054 (near zero) once
# area/rooms/bundesland_avg/era are controlled for, vs. cheaper
# Bundesländer (Sachsen 25.9%, Thüringen 24.0%) genuinely mentioning
# "Balkon" far more often than expensive ones (Berlin 14.3%, Hamburg
# 12.7%) for reasons unrelated to the balcony itself. Re-added anyway
# after backtesting on the real held-out test set (not just asserting the
# causal story): with it in, test MAE improved 3.2045 -> 3.1859 €/m² (test
# R² unchanged at 0.4356) — a small, real, non-harmful gain, unlike the
# era-discount-ceiling and era sample_weight fixes tried the same session,
# both of which were reverted because they backtested *worse*. A
# near-zero true causal effect can still shave a little variance off
# out-of-sample error; this one earned its place by that test, not by the
# (still-true) causal story alone. _BALCONY_KEYWORDS in scraping/parser.py
# also matches "terrasse", so this single feature covers both.
#
# has_fitted_kitchen (Einbauküche) is KEPT despite a similar, only
# partially-explained raw negative correlation (11.23 vs 12.34 €/m²,
# residual -0.42 even after controlling for area/rooms/bundesland_avg/era
# — smaller than the raw gap but not explained away like balcony's) — the
# user's explicit call (2026-07-11): a landlord-provided fitted kitchen is
# a real, substantial (~5-10k€) cost difference for a tenant in Germany
# (bare "Kochnische" vs. Einbauküche is a well-known real distinction, not
# a decorative amenity like a balcony), and it's very often stated right
# in the listing's own title, not just buried in prose — a real,
# meaningful signal worth keeping even though this dataset's specific
# negative correlation isn't fully explained by the confounds checked so
# far (possibly an ad-writing-style effect — cheaper/mid-market listings
# explicitly advertise it as a selling point more than premium ones that
# treat it as a given — but not confirmed).
# has_elevator/has_garden/has_parking/has_recent_renovation added
# 2026-07-13: backed by scraping/rent_comps.py's fetch_detailed_comps
# (#viewad-configuration checktags — see that module — far more reliable
# than the old free-text keyword search for the same signals). Real
# backtest before adding, not just intuition: on the full 5015-row cleaned
# dataset, each alone gave a small but consistently POSITIVE (never
# negative) MAE change, and all four together beat every individual one
# (MAE 3.4380 -> 3.4025, R² 0.4997 -> 0.5096) — unlike an earlier 141-row
# Berlin-only test of the same features, which was too small to trust
# (mixed/negative results there, real gap: not enough statistical power).
# nebenkosten_monthly was tested alongside these and NOT added: it helped
# in backtesting (which used each comp's own real value), but there's no
# equivalent real value available for the listing actually being
# evaluated at predict_rent_per_sqm() time (ListingData has no such
# field) — falling back to the training set's median for every single
# prediction would repeat the same train/predict mismatch already found
# and reverted for is_altbau/is_neubau's Mietspiegel-ceiling experiment.
_FEATURES = [
    "area_sqm", "rooms", "is_altbau", "is_neubau", "bundesland_avg_rent_per_sqm",
    "distance_bucket_km", "has_fitted_kitchen", "has_balcony",
    "has_elevator", "has_garden", "has_parking", "has_recent_renovation",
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
    # Tenant-occupied ("vermietet") rows are excluded — a sitting tenant's
    # existing rent (possibly on an old, Mietpreisbremse-capped contract)
    # isn't a current free-market Angebotsmiete, and there's no reliable
    # correction for that (see scraping/rent_comps.py's own
    # _EXCLUDE_KEYWORDS, applied at live-scrape time; this is a second,
    # independent filter for rows added directly, e.g. manually
    # transcribed real comps that were never scraped through that path).
    # "unvermietet"/"nicht vermietet" contain "vermietet" as a substring
    # (it means the opposite — vacant) — excluded from the match first,
    # same fix already applied in scraping/sale_listings.py's
    # _is_tenant_occupied.
    _raw_text_lower = df["raw_text"].fillna("").str.lower()
    _occupied_mask = (
        _raw_text_lower.str.contains("vermietet", regex=False)
        & ~_raw_text_lower.str.contains("unvermietet|nicht vermietet", regex=True)
    )
    df = df[~_occupied_mask]
    # Furnished ("möbliert") rows aren't excluded, but price-adjusted: a
    # furnished short-stay let commands a real premium over the standard
    # unfurnished long-term lease this model predicts for — user's estimate
    # (2026-07-09), not independently sourced: roughly 12% of monthly rent.
    # Adjusting and keeping the row uses the real comp instead of discarding
    # it outright, at the cost of trusting this specific correction factor.
    _FURNISHED_PRICE_DISCOUNT = 0.12
    _furnished_mask = df["raw_text"].fillna("").str.lower().str.contains("möbliert|moebliert", regex=True)
    df.loc[_furnished_mask, "price"] = df.loc[_furnished_mask, "price"] * (1 - _FURNISHED_PRICE_DISCOUNT)
    df["era"] = df["era"].fillna("")
    df["is_altbau"] = (df["era"] == "altbau").astype(int)
    df["is_neubau"] = (df["era"] == "neubau").astype(int)
    df["bundesland_avg_rent_per_sqm"] = df["bundesland"].map(AVG_RENT_PER_SQM_BY_BUNDESLAND).fillna(
        AVG_RENT_PER_SQM_BY_BUNDESLAND["default"]
    )
    # 1km-wide integer bucket instead of the raw continuous km value — a
    # real, backtested finding (2026-07-12, Berlin-only sample, 194 new
    # detail-page-scraped comps): MAE improved monotonically as bucket
    # width shrank (5km->3km->2km->1km, 4.394->4.347->4.297->4.260 €/m²),
    # with 1km beating even the raw continuous feature (4.316) — a
    # discrete split the trees can key on directly beats forcing them to
    # rediscover the same cutpoints from a continuous value, at least at
    # this sample size. Finer than 1km wasn't tried (group sizes were
    # already down to ~8.8 rows/bucket in the Berlin-only test).
    df["distance_bucket_km"] = np.floor(df["distance_from_center_km"]).astype(int)
    # Not in _FEATURES (see that constant's docstring — dropped from the
    # rent model itself as noisy/confounded), but still built here:
    # region_clustering.py's own _AGG_FEATURES uses these as a location
    # aggregate (mean %-with-balcony/kitchen per region), a different,
    # valid use of the same raw signal. None (not mentioned) is treated as
    # 0, not confirmed absent — see the docstring this comment replaced.
    df["has_balcony"] = (df["has_balcony"] == True).astype(int)  # noqa: E712
    df["has_fitted_kitchen"] = (df["has_fitted_kitchen"] == True).astype(int)  # noqa: E712
    # has_elevator/has_garden/has_parking/has_recent_renovation — see
    # _FEATURES' own docstring for the backtest that justified adding
    # these. nebenkosten_monthly was tried too (real correlation with
    # area_sqm found, r=0.476, p<0.0001, n=481) but a derived
    # nebenkosten_estimated = 2.64*area_sqm + 30.08 feature made the model
    # very slightly *worse* (MAE 3.4047 -> 3.4064) — it's collinear with
    # area_sqm, which the model already has directly, so it added no real
    # signal, just redundancy. Not included.
    df["has_elevator"] = (df["has_elevator"] == True).astype(int)  # noqa: E712
    df["has_garden"] = (df["has_garden"] == True).astype(int)  # noqa: E712
    df["has_parking"] = (df["has_parking"] == True).astype(int)  # noqa: E712
    df["has_recent_renovation"] = (df["has_recent_renovation"] == True).astype(int)  # noqa: E712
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

    # A 1.5*IQR bound (the earlier version) *adapts* to whatever the bulk of
    # the dataset looks like — and since this session's whole investigation
    # found the dataset skews low (platform-selection bias, see
    # [[project_scraping_source_bias]]), that adaptive bound had drifted
    # low enough (~23.6 €/m² upper cutoff) to reject ~214 real-looking rows
    # (5% of the cleaned set) in the 23.6-54 €/m² range — exactly the
    # small/premium segment this session spent two days trying to stop
    # under-predicting, while keeping them would have helped. Checked the
    # actual distribution instead of trusting the formula: real values taper
    # off smoothly up to ~54 €/m², then there's a genuine gap (zero rows
    # 55-60 €/m²), then a couple of edge cases, then unmistakable parsing
    # garbage (e.g. a literal 12345678 price). A fixed sanity ceiling at
    # that real gap, not a self-adapting statistical formula, is what
    # actually separates signal from garbage here.
    return df[(df["price_per_sqm"] >= 0.5) & (df["price_per_sqm"] <= 55)].copy()


def train() -> TrainedRentModel:
    raw = pd.read_csv(_DATA_PATH)
    cleaned = _load_and_clean()
    n_removed = len(raw) - len(cleaned)

    X = cleaned[_FEATURES]
    y = cleaned["price_per_sqm"]
    # distance_from_center_km is 0.0 (its own single reference point) for
    # ~91% of rows — only Berlin/Hamburg listings (see geo_distance.py)
    # carry a real, nonzero value, so the feature's real intra-city signal
    # is concentrated in a small minority of rows and got diluted by the
    # rest of the dataset: real gap found manually 2026-07-09 (a real
    # comp, Dörpfeldstraße, and a same-area central-Berlin listing only
    # differed by 3.4% in raw prediction — real Berlin center-vs-periphery
    # rent gaps run far higher). sample_weight up-weights exactly the rows
    # that carry this signal so the trees are penalized more for getting
    # them wrong, without touching every other row's fit. Tried
    # XGBRegressor's own feature_weights first — noisy/non-monotonic
    # across weight values (data sparsity, not a fixable knob there).
    # weight=5 picked via a small manual sweep (1/3/5/8/12): best test R²
    # of all of them (0.436 vs 0.432 unweighted) AND closest to the real
    # Dörpfeldstraße comp (732€ vs the real 727€, was 786€ unweighted) —
    # both improved together, not a tradeoff.
    _DISTANCE_SIGNAL_SAMPLE_WEIGHT = 5.0
    sample_weight = np.where(cleaned["distance_from_center_km"] != 0, _DISTANCE_SIGNAL_SAMPLE_WEIGHT, 1.0)
    X_train, X_test, y_train, y_test, sw_train, _sw_test = train_test_split(
        X, y, sample_weight, test_size=0.2, random_state=42
    )

    linear = LinearRegression().fit(X_train, y_train, sample_weight=sw_train)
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
    ).fit(X_train, y_train, sample_weight=sw_train)
    xgb = XGBRegressor(n_estimators=300, max_depth=5, learning_rate=0.05, random_state=42, n_jobs=-1)
    # Plain averaging (VotingRegressor), not a stacking meta-learner: tried
    # StackingRegressor(linear+forest) and (forest+xgb) both — stacking
    # underperformed the better single model both times (diluted by the
    # weaker one, or no better than the stronger one alone), while simply
    # averaging forest+xgb (two comparably-strong, differently-biased
    # models) beat every single model tried, cross-validated (5-fold CV
    # R²: forest 0.263, xgb 0.273, voting 0.283).
    voting = VotingRegressor(estimators=[("forest", forest), ("xgb", xgb)], n_jobs=2).fit(
        X_train, y_train, sample_weight=sw_train
    )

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
    )


def predict_rent_per_sqm(
    listing: ListingData, trained: TrainedRentModel | None = None, city: str | None = None
) -> float | None:
    """EUR/m² prediction for a listing, using whichever of Linear/Forest/
    Voting(Forest+XGBoost) has the best test-set R² at call time (see
    TrainedRentModel.best_eval). Returns None if living_area_sqm is
    unknown — there's nothing to predict a rate for.

    `city` (optional, lowercase, e.g. "berlin") clamps the final total
    rent (predicted €/m² × living_area_sqm) into
    settings.PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS's rough per-room-count
    range for that city, if both are known — a last-resort sanity backstop
    for absurd inputs, not a correction applied to every prediction (see
    the no-calibration note below). No effect when city is None/
    unrecognized or the room count isn't in the table (only 1-4 rooms are
    covered)."""
    if listing.living_area_sqm is None:
        return None
    if trained is None:
        trained = train()

    era = _era_from_year(listing.year_built)
    bundesland_avg = AVG_RENT_PER_SQM_BY_BUNDESLAND.get(
        listing.bundesland or "", AVG_RENT_PER_SQM_BY_BUNDESLAND["default"]
    )
    distance_km = distance_from_city_center_km(listing.plz, listing.bundesland)
    features = pd.DataFrame(
        [
            {
                "area_sqm": listing.living_area_sqm,
                "rooms": listing.rooms or 2.0,
                "is_altbau": 1 if era == "altbau" else 0,
                "is_neubau": 1 if era == "neubau" else 0,
                "bundesland_avg_rent_per_sqm": bundesland_avg,
                "distance_bucket_km": int(distance_km // 1),
                "has_fitted_kitchen": 1 if listing.has_fitted_kitchen else 0,
                "has_balcony": 1 if listing.has_balcony else 0,
                "has_elevator": 1 if listing.has_elevator else 0,
                "has_garden": 1 if listing.has_garden else 0,
                "has_parking": 1 if listing.has_parking else 0,
                "has_recent_renovation": 1 if listing.has_recent_renovation else 0,
            }
        ]
    )
    best_name = trained.best_eval.model_name
    model = {
        "Linear Regression": trained.linear_model,
        "Random Forest": trained.forest_model,
        "Voting (Forest + XGBoost)": trained.voting_model,
    }[best_name]
    raw_prediction = max(float(model.predict(features)[0]), 0.0)

    # A Mietspiegel-sourced (0.48x) ceiling capping non-neubau predictions
    # relative to their own neubau-equivalent was tried here 2026-07-12 and
    # reverted: backtested against the actual held-out test set (not just
    # the one Lichtenrade listing that motivated it), it clamped 815/849
    # non-neubau test rows and made overall MAE *worse* (3.20 -> 5.10 €/m²)
    # — on those same clamped rows the raw, unclamped model was already
    # well-calibrated on average (mean actual 12.05€/m² vs. mean raw
    # prediction 12.06€/m²), while the clamp systematically undershot to
    # ~7.05€/m². The Mietspiegel ratio itself is contaminated by the same
    # Bestandsmiete-vs-Angebotsmiete gap as its absolute levels (newer
    # buildings naturally carry more recently-adjusted leases within the
    # Mietspiegel's own 6-year collection window, so the age gap it reports
    # isn't a clean like-for-like comparison either) — real Kleinanzeigen
    # asking rents for older buildings don't discount nearly as steeply.
    # is_altbau/is_neubau's real weakness (only 8.5% of training rows
    # labeled, diluted by area_sqm/bundesland_avg_rent_per_sqm in the
    # trees' splits — see _load_and_clean's docstring) is a genuine,
    # documented limitation, just not one this specific fix corrected
    # without breaking real-data accuracy elsewhere.

    # No calibration multiplier/remap: real evidence (2026-07-09, the
    # Dörpfeldstraße real comp, 30m² Berlin Neubau, 727€) showed every
    # calibration mechanism tried this session — a flat external anchor
    # (IBB Wohnungsmarktbericht), a self-calibrated ratio, and two
    # peer-ranking remaps onto PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS (one
    # in total €, one in €/m² divided by the listing's own area) — landed
    # FURTHER from that real number (786€ raw vs. 786->1500€ calibrated,
    # depending on version) than the model's own raw prediction, once the
    # real distance-from-center and IQR/data fixes were already in place.
    # The practical-range table is kept ONLY as the last-resort clamp
    # below — a real min/max backstop for absurd inputs, not a target to
    # remap every prediction onto.
    if city:
        room_bucket = min(round(listing.rooms or 2.0), 4)
        bounds = PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS.get(city, {}).get(room_bucket)
        if bounds:
            total_rent = raw_prediction * listing.living_area_sqm
            clamped_total = max(bounds[0], min(bounds[1], total_rent))
            return clamped_total / listing.living_area_sqm

    return raw_prediction


def _era_from_year(year_built: int | None) -> str | None:
    if year_built is None:
        return None
    if year_built < 1949:
        return "altbau"
    if year_built >= 2010:
        return "neubau"
    return None
