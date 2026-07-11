import pytest

from core.plz_bundesland import bundesland_from_plz


@pytest.mark.parametrize(
    "plz,expected",
    [
        ("10115", "Berlin"),
        ("80331", "Bayern"),
        ("20095", "Hamburg"),
        ("50667", "NRW"),
        ("60311", "Hessen"),
        ("70173", "Baden-Württemberg"),
        ("04109", "Sachsen"),
        ("30159", "Niedersachsen"),
        ("28195", "Bremen"),
        ("24103", "Schleswig-Holstein"),
        ("55116", "Rheinland-Pfalz"),
        ("06108", "Sachsen-Anhalt"),
        ("66111", "Saarland"),
        ("98617", "Thüringen"),
        ("19053", "Mecklenburg-Vorpommern"),
        ("14467", "Brandenburg"),
    ],
)
def test_bundesland_from_plz_known_cities(plz, expected):
    assert bundesland_from_plz(plz) == expected


def test_bundesland_from_plz_invalid_input():
    assert bundesland_from_plz("not-a-plz") is None
    assert bundesland_from_plz("123") is None
    assert bundesland_from_plz("") is None
