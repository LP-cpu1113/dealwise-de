from core.models import ListingData
from scraping.rent_comps import estimate_rent


def _listing(**overrides) -> ListingData:
    defaults = dict(source_url="t", source_site="manual", purchase_price=300000.0)
    defaults.update(overrides)
    return ListingData(**defaults)


def test_estimate_rent_prefers_listed_rent_over_everything():
    listing = _listing(listed_rent=999.0, bundesland="Berlin", year_built=2017, living_area_sqm=30.0)
    rent, source = estimate_rent(listing)
    assert rent == 999.0
    assert source == "the listing's own stated rent"


def test_estimate_rent_uses_berlin_neubau_benchmark_when_no_live_comps(monkeypatch):
    """Real gap found manually: the trained model's own Neubau signal was
    too thin (fixed this session, still imperfect) — a sourced external
    benchmark takes priority over the model for Berlin, built 2015+."""
    monkeypatch.setattr("scraping.rent_comps.find_comparable_rent_per_sqm", lambda *a, **kw: None)
    listing = _listing(bundesland="Berlin", year_built=2017, living_area_sqm=30.0)

    rent, source = estimate_rent(listing)

    assert rent == 30.0 * 20.06
    assert "Berlin Neubau" in source


def test_estimate_rent_skips_neubau_benchmark_for_older_berlin_listing(monkeypatch):
    monkeypatch.setattr("scraping.rent_comps.find_comparable_rent_per_sqm", lambda *a, **kw: None)
    monkeypatch.setattr("scraping.rent_comps.predict_rent_per_sqm", lambda listing: 12.0)
    listing = _listing(bundesland="Berlin", year_built=1990, living_area_sqm=30.0)

    rent, source = estimate_rent(listing)

    assert source == "a trained hedonic regression model"
    assert rent == 30.0 * 12.0


def test_estimate_rent_skips_neubau_benchmark_outside_berlin(monkeypatch):
    monkeypatch.setattr("scraping.rent_comps.find_comparable_rent_per_sqm", lambda *a, **kw: None)
    monkeypatch.setattr("scraping.rent_comps.predict_rent_per_sqm", lambda listing: 12.0)
    listing = _listing(bundesland="Bayern", year_built=2017, living_area_sqm=30.0)

    rent, source = estimate_rent(listing)

    assert source == "a trained hedonic regression model"


def test_estimate_rent_live_comps_still_win_over_neubau_benchmark(monkeypatch):
    """Real, current comps near the property are still the most precise
    tier — the sourced benchmark is a fallback for when they're missing,
    not a replacement for real local data."""
    monkeypatch.setattr("scraping.rent_comps.extract_plz", lambda location: "10115")
    monkeypatch.setattr("scraping.rent_comps.find_comparable_rent_per_sqm", lambda *a, **kw: 25.0)
    listing = _listing(bundesland="Berlin", year_built=2017, living_area_sqm=30.0, location="10115 Berlin")

    rent, source = estimate_rent(listing)

    assert rent == 30.0 * 25.0
    assert source == "real comparable rentals nearby (Kleinanzeigen)"
