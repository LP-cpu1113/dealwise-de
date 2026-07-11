from scraping.sale_listings import SaleCandidate, _is_tenant_occupied, _parse_sale_card, find_similar_deals


def test_is_tenant_occupied_detects_vermietet_in_the_title():
    """"Vermietet" is very often the very first word of the title itself
    (e.g. "Vermietet! 1-Zimmer-Wohnung in Toplage am Savignyplatz") — real
    example that surfaced this gap during manual testing."""
    assert _is_tenant_occupied("Vermietet! 1-Zimmer-Wohnung in Toplage am Savignyplatz") is True


def test_is_tenant_occupied_does_not_false_positive_on_unvermietet():
    assert _is_tenant_occupied("Charmante Altbauwohnung, unvermietet, frei ab sofort") is False


def test_is_tenant_occupied_none_when_not_mentioned():
    assert _is_tenant_occupied("3-Zimmer-Wohnung mit Balkon in Charlottenburg") is None


def test_parse_sale_card_extracts_price_area_rooms_and_real_title():
    text = (
        "Top Inserat\n"
        "2-Zimmer-Wohnung nebst Balkon\n"
        "360.000 €\n"
        "Kaufpreis\n"
        "10119 Berlin\n"
        "Fläche\n"
        "55 m²\n"
        "Zimmer\n"
        "2"
    )
    candidate = _parse_sale_card("/wohnen/9704820", text)
    assert candidate is not None
    assert candidate.href == "https://www.immobilien.de/wohnen/9704820"
    assert candidate.source == "immobilien.de"
    assert candidate.price == 360000.0
    assert candidate.area_sqm == 55.0
    assert candidate.rooms == 2.0
    assert candidate.plz == "10119"
    # Real title, not the "Top Inserat" promo tag on the line before it.
    assert candidate.title == "2-Zimmer-Wohnung nebst Balkon"
    assert candidate.has_balcony is True


def test_parse_sale_card_handles_amenity_tags_before_title():
    text = (
        "Balkon\nEinbauküche\nPremium\n"
        "Bezugsfreie 3-Zi. Wohnung mit 2 Bädern, Balkon, Stellplatz & Concierge-Service in Prenzlauer Berg\n"
        "575.000 €\nKaufpreis\n8582,09 € / m²\n10435 Berlin\nFläche\n67 m²\nZimmer\n3\nEtage"
    )
    candidate = _parse_sale_card("/wohnen/9708565", text)
    assert candidate is not None
    assert candidate.title.startswith("Bezugsfreie 3-Zi.")
    assert candidate.has_fitted_kitchen is True


def test_parse_sale_card_returns_none_without_price_or_area():
    assert _parse_sale_card("/wohnen/x", "Some listing with no numbers at all") is None


def test_find_similar_deals_filters_out_over_budget_and_ranks_by_yield(monkeypatch):
    candidates = [
        SaleCandidate(
            href="https://www.immobilien.de/wohnen/1", source="immobilien.de", title="Cheap high-yield",
            price=150000, area_sqm=50, rooms=2, plz="10115", has_balcony=None, has_fitted_kitchen=None,
            is_tenant_occupied=None, is_provisionsfrei=None, year_built=None,
        ),
        SaleCandidate(
            href="https://www.immobilien.de/wohnen/2", source="immobilien.de", title="Over budget",
            price=999000, area_sqm=200, rooms=5, plz="10115", has_balcony=None, has_fitted_kitchen=None,
            is_tenant_occupied=None, is_provisionsfrei=None, year_built=None,
        ),
        SaleCandidate(
            href="https://www.quoka.de/anzeigen/x.html", source="quoka.de", title="Affordable, lower yield",
            price=380000, area_sqm=90, rooms=3, plz="10115", has_balcony=None, has_fitted_kitchen=None,
            is_tenant_occupied=None, is_provisionsfrei=None, year_built=None,
        ),
        SaleCandidate(
            href="https://www.immobilien.de/wohnen/3", source="immobilien.de", title="Vermietet, cheap",
            price=100000, area_sqm=40, rooms=1, plz="10115", has_balcony=None, has_fitted_kitchen=None,
            is_tenant_occupied=True, is_provisionsfrei=None, year_built=None,
        ),
    ]
    monkeypatch.setattr("scraping.sale_listings.fetch_sale_candidates", lambda city_slug: candidates)

    suggestions = find_similar_deals(budget=400000, city_slug="berlin", max_results=5)

    assert {s.candidate.href for s in suggestions} == {
        "https://www.immobilien.de/wohnen/1", "https://www.quoka.de/anzeigen/x.html",
    }
    assert all(s.candidate.price <= 400000 for s in suggestions)
    assert all(not s.candidate.is_tenant_occupied for s in suggestions)
    assert suggestions[0].gross_yield >= suggestions[-1].gross_yield
