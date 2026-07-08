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
        "has_balcony": 0, "has_fitted_kitchen": 0,
    }])
    assert predicted == max(float(expected_model.predict(features)[0]), 0.0)
