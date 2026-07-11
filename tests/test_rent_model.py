import pytest

from core.models import ListingData
from phase2.rent_model.model import predict_rent_per_sqm, train


def test_train_produces_evaluated_models_on_real_data():
    result = train()
    assert result.linear_eval.n_test > 0
    assert result.forest_eval.n_test > 0
    # Sanity bound, not a pin to today's exact row count — the training set
    # grows whenever collect_training_data.py is rerun with more locations.
    assert 0 < result.linear_eval.n_train + result.linear_eval.n_test < 10000


def test_train_removes_some_outliers():
    """The raw scrape has known noise (price/m² from 0.01 to 240) — the IQR
    filter should remove at least some of it, not zero rows."""
    result = train()
    assert result.n_removed_as_outliers > 0


def test_more_area_reduces_price_per_sqm_coefficient_direction():
    """Economies of scale: larger units typically cost less per m², a
    well-established real-estate pricing pattern this dataset should show."""
    result = train()
    assert result.coefficients["area_sqm"] < 0


def test_predict_rent_per_sqm_returns_none_without_living_area():
    listing = ListingData(source_url="t", source_site="manual", purchase_price=100000, living_area_sqm=None)
    assert predict_rent_per_sqm(listing) is None


def test_predict_rent_per_sqm_returns_a_positive_rate():
    listing = ListingData(
        source_url="t", source_site="manual", purchase_price=300000,
        living_area_sqm=70.0, rooms=2.0, year_built=2015, bundesland="Berlin",
    )
    predicted = predict_rent_per_sqm(listing, trained=train())
    assert predicted is not None
    assert predicted > 0


def test_predict_rent_per_sqm_applies_no_calibration_multiplier():
    """No calibration ratio/remap is applied — real evidence (2026-07-09,
    the Dörpfeldstraße real comp, 30m² Berlin Neubau, real asking rent
    727€) showed every calibration mechanism tried this session (a flat
    external anchor from the IBB Wohnungsmarktbericht, a self-calibrated
    ratio, and two peer-ranking remaps onto
    settings.PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS) landed FURTHER from
    that real number than the model's own raw prediction, once the real
    distance-from-center (geo_distance.py) and IQR/data fixes were already
    in place. predict_rent_per_sqm's output must equal the underlying
    model's raw prediction exactly (city=None, so the practical-range
    clamp — a backstop for absurd inputs only — has nothing to clamp
    against)."""
    import pandas as pd

    fit = train()
    listing = ListingData(
        source_url="t", source_site="manual", purchase_price=300000,
        living_area_sqm=30.0, rooms=1.0, year_built=2017, bundesland="Berlin", plz="10115",
    )
    predicted = predict_rent_per_sqm(listing, trained=fit)

    best_model = {
        "Linear Regression": fit.linear_model,
        "Random Forest": fit.forest_model,
        "Voting (Forest + XGBoost)": fit.voting_model,
    }[fit.best_eval.model_name]
    raw_features = pd.DataFrame([{
        "area_sqm": 30.0, "rooms": 1.0, "is_altbau": 0, "is_neubau": 1,
        "bundesland_avg_rent_per_sqm": 17.86, "distance_from_center_km": 0.0,
        "has_fitted_kitchen": 0,
    }])
    raw_prediction = max(float(best_model.predict(raw_features)[0]), 0.0)

    assert predicted == pytest.approx(raw_prediction)


def test_predict_rent_per_sqm_clamps_to_practical_city_range_when_given():
    """settings.PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS is a last-resort
    sanity backstop on the raw prediction — a deliberately absurd input
    (huge area, cheap Bundesland) should still land inside Berlin's rough
    1-room range when city="berlin" is passed, and NOT be clamped when it
    isn't."""
    fit = train()
    listing = ListingData(
        source_url="t", source_site="manual", purchase_price=100000,
        living_area_sqm=500.0, rooms=1.0, bundesland="Sachsen-Anhalt",
    )
    unclamped = predict_rent_per_sqm(listing, trained=fit)
    clamped_per_sqm = predict_rent_per_sqm(listing, trained=fit, city="berlin")

    from config.settings import PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS
    lo, hi = PRACTICAL_RENT_RANGE_BY_CITY_AND_ROOMS["berlin"][1]

    assert unclamped * 500.0 > hi  # the deliberately absurd input really is out of range unclamped
    assert lo <= clamped_per_sqm * 500.0 <= hi


def test_predict_rent_per_sqm_uses_the_better_performing_model():
    listing = ListingData(source_url="t", source_site="manual", purchase_price=300000, living_area_sqm=70.0)
    fit = train()
    expected_model = {
        "Linear Regression": fit.linear_model,
        "Random Forest": fit.forest_model,
        "Voting (Forest + XGBoost)": fit.voting_model,
    }[fit.best_eval.model_name]
    predicted = predict_rent_per_sqm(listing, trained=fit)
    import pandas as pd
    features = pd.DataFrame([{
        "area_sqm": 70.0, "rooms": 2.0, "is_altbau": 0, "is_neubau": 0,
        "bundesland_avg_rent_per_sqm": 12.78, "distance_from_center_km": 0.0,
        "has_fitted_kitchen": 0,
    }])
    # n_jobs=-1 parallelized fit/predict can introduce tiny (ULP-level)
    # floating-point differences between two separate .predict() calls on
    # the same fitted model, from non-associative summation order across
    # threads — approx, not exact equality, is the correct comparison here.
    assert predicted == pytest.approx(max(float(expected_model.predict(features)[0]), 0.0))
