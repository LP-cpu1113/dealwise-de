import os

import pytest

# core/ imports config.settings, which requires ANTHROPIC_API_KEY at import
# time. Tests never call the Claude API, so a dummy value is fine.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key-for-pytest")


@pytest.fixture(autouse=True)
def no_live_rate_calibration(monkeypatch):
    """core.rate_calibration reads phase2/bank_comparison/cache.json (or
    live-scrapes if it's missing/stale) — gitignored, so its presence and
    contents differ machine to machine. Tests must not depend on that, so
    calibration is neutralized by default; tests that specifically exercise
    it (tests/test_rate_calibration.py) override this themselves."""
    monkeypatch.setattr("core.rate_calibration.get_live_market_offset", lambda: None)
