import pytest

from scraping.playwright_scraper import (
    _EXTRACTORS,
    UnsupportedSourceError,
    _detect_source,
    _extract_quoka,
)


@pytest.mark.parametrize("url,expected", [
    ("https://www.kleinanzeigen.de/s-anzeige/x/123", "kleinanzeigen.de"),
    ("https://www.immobilien.de/wohnen/9704148", "immobilien.de"),
    ("https://www.quoka.de/anzeigen/immobilienmarkt/immobilien/x.html", "quoka.de"),
])
def test_detect_source_recognizes_all_three_supported_hosts(url, expected):
    assert _detect_source(url) == expected


@pytest.mark.parametrize("url", [
    "https://www.immobilienscout24.de/expose/123",
    "https://www.immowelt.de/expose/123",
    "https://www.markt.de/anzeige/123",
])
def test_detect_source_still_blocks_agb_prohibited_hosts(url):
    with pytest.raises(UnsupportedSourceError):
        _detect_source(url)


def test_detect_source_raises_for_unrecognized_host():
    with pytest.raises(ValueError):
        _detect_source("https://www.example.com/listing/1")


def test_every_supported_source_has_a_registered_extractor():
    from config.settings import SUPPORTED_SOURCES
    assert set(SUPPORTED_SOURCES) == set(_EXTRACTORS.keys())


def test_quoka_key_map_normalizes_area_and_room_labels_for_shared_parser(monkeypatch):
    """_extract_quoka must remap Quoka's own field labels ('Wohnfläche (qm)',
    'Zimmerzahl') to the names scraping/parser.py's shared to_listing_data()
    looks up ('Wohnfläche', 'Zimmer') -- otherwise area/rooms silently come
    back as None for every Quoka listing."""

    class FakeLocator:
        def __init__(self, text=""):
            self._text = text

        @property
        def first(self):
            return self

        def count(self):
            return 1 if self._text else 0

        def inner_text(self):
            return self._text

        def evaluate(self, _js):
            return self._text

    class FakePage:
        def locator(self, selector):
            if selector == "h1":
                return FakeLocator("Test title")
            if selector == ".product-price":
                return FakeLocator("390 000\nEUR verhandelbar")
            if selector == ".fa-map-marker":
                return FakeLocator("")
            if selector == ".article-description":
                return FakeLocator("A description")
            return FakeLocator("")

        def eval_on_selector_all(self, selector, _js):
            if selector == ".article-attributes .attribute-item":
                return [["PLZ", "13465"], ["Zimmerzahl", "2,5"], ["Wohnfläche (qm)", "86"]]
            return []

    raw = _extract_quoka(FakePage())
    assert raw["details"]["Wohnfläche"] == "86"
    assert raw["details"]["Zimmer"] == "2,5"
