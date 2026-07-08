import pytest

from scraping.parser import (
    _is_provisionsfrei,
    _mentions_any,
    parse_area,
    parse_energy_class,
    parse_hausgeld_from_text,
    parse_last_renovated_year,
    parse_price,
)


def test_parse_price_handles_german_thousands_separator():
    assert parse_price("450.000 €") == 450000.0


def test_parse_price_returns_none_for_non_numeric_placeholders():
    assert parse_price("VB") is None
    assert parse_price("Preis auf Anfrage") is None


def test_parse_area_handles_german_decimal_comma():
    assert parse_area("78,5 m²") == 78.5


def test_parse_energy_class_extracts_letter():
    assert parse_energy_class("Energieeffizienzklasse: D") == "D"
    assert parse_energy_class("no mention here") is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Die Wohnung wurde 2018 vollständig saniert und verfügt über eine Einbauküche.", 2018),
        ("Kernsanierung 2020, Aufzug vorhanden.", 2020),
        ("renoviert: 2015", 2015),
        ("2019 im Zuge einer Modernisierung komplett neu ausgestattet.", 2019),
        ("Nach umfassender Renovierung im Jahr 2021 bezugsfertig.", 2021),
        ("Diese charmante 2-Zimmer-Wohnung im Erdgeschoss eines gepflegten Altbaus.", None),
    ],
)
def test_parse_last_renovated_year(text, expected):
    assert parse_last_renovated_year(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Baujahr 1905, keine Renovierung bekannt.",
        "Baujahr 1960, nicht renoviert.",
        "Baujahr 1972, ohne Sanierung.",
    ],
)
def test_parse_last_renovated_year_ignores_negated_mentions(text):
    """A year near a negated renovation keyword ("keine Renovierung") isn't
    a real renovation date — it's very plausibly the Baujahr instead."""
    assert parse_last_renovated_year(text) is None


def test_mentions_any_returns_none_not_false_when_missing():
    """Absence of a keyword means "not mentioned", not "confirmed absent" —
    should never return False."""
    assert _mentions_any("nothing relevant here", ("einbauküche", "ebk")) is None
    assert _mentions_any(None, ("balkon",)) is None


def test_mentions_any_is_case_insensitive():
    assert _mentions_any("Mit EINBAUKÜCHE und Balkon", ("einbauküche",)) is True


def test_parse_hausgeld_from_text_finds_amount_past_an_intervening_year():
    """Real gap found manually: "Hausgeld betrug im Abrechnungsjahr 2024
    rund 230,70 € pro Monat" — the year between the keyword and the amount
    broke an earlier, stricter version of this regex."""
    text = "Das Hausgeld betrug im Abrechnungsjahr 2024 rund 230,70 € pro Monat"
    assert parse_hausgeld_from_text(text) == 230.7


def test_parse_hausgeld_from_text_none_when_not_mentioned():
    assert parse_hausgeld_from_text("Keine Angaben zu laufenden Kosten.") is None


def test_is_provisionsfrei_detects_keyword_in_title():
    """Real example: "PROVISIONSFREIES HAUPTSTADT-INVESTMENT: ..." — the
    word is very often the first word of the title itself."""
    assert _is_provisionsfrei("PROVISIONSFREIES HAUPTSTADT-INVESTMENT: MODERNES APARTMENT", None, {}) is True


def test_is_provisionsfrei_detects_structured_field():
    assert _is_provisionsfrei(None, None, {"Maklerprovision": "keine Provision, courtagefrei"}) is True


def test_is_provisionsfrei_none_when_a_real_fee_is_stated():
    assert _is_provisionsfrei(None, None, {"Maklerprovision": "3,57 % inkl. MwSt."}) is None


def test_kitchen_keywords_catch_bare_kueche_mention():
    """Real gap found manually: "Neue Küche" in a description was missed
    because the keyword list only had "einbauküche"/"ebk"."""
    from scraping.parser import _KITCHEN_KEYWORDS
    assert _mentions_any("Komplettrenovierung erfolgt, Neue Küche", _KITCHEN_KEYWORDS) is True
