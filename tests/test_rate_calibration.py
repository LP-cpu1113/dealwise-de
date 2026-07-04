from config.settings import ASSUMED_INTEREST_RATES
from core.rate_calibration import get_calibrated_rate, get_live_market_offset
from phase2.bank_comparison.models import BankRate


def _bank_rate(effective_rate: float) -> BankRate:
    return BankRate(
        bank="Test Bank", term_label="10 Jahre", sollzins=effective_rate - 0.001,
        effective_rate=effective_rate, conditions="test", source_url="https://example.com",
    )


def test_no_live_data_returns_none_offset(monkeypatch):
    monkeypatch.setattr("phase2.bank_comparison.scraper.get_bank_rates", lambda: ([], None))
    assert get_live_market_offset() is None


def test_live_data_failure_returns_none_offset(monkeypatch):
    def _raise():
        raise RuntimeError("network down")

    monkeypatch.setattr("phase2.bank_comparison.scraper.get_bank_rates", lambda: _raise())
    assert get_live_market_offset() is None


def test_calibrated_rate_falls_back_to_static_when_no_live_data(monkeypatch):
    monkeypatch.setattr("core.rate_calibration.get_live_market_offset", lambda: None)
    assert get_calibrated_rate(10, 80) == ASSUMED_INTEREST_RATES[10][80]


def test_calibrated_rate_shifts_by_live_offset(monkeypatch):
    monkeypatch.setattr("core.rate_calibration.get_live_market_offset", lambda: 0.005)
    assert get_calibrated_rate(10, 80) == ASSUMED_INTEREST_RATES[10][80] + 0.005


def test_calibrated_rate_never_goes_negative(monkeypatch):
    monkeypatch.setattr("core.rate_calibration.get_live_market_offset", lambda: -10.0)
    assert get_calibrated_rate(10, 80) == 0.0


def test_live_offset_reflects_average_of_scraped_rates(monkeypatch):
    rates = [_bank_rate(0.04), _bank_rate(0.05)]
    monkeypatch.setattr("phase2.bank_comparison.scraper.get_bank_rates", lambda: (rates, None))
    offset = get_live_market_offset()
    static_reference = ASSUMED_INTEREST_RATES[10][80]
    assert offset == (0.045 - static_reference)
