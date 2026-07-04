import numpy as np
import pytest

from phase2.rate_forecast.forecasting import backtest, fit_holt, forecast


def test_fit_holt_requires_at_least_3_points():
    with pytest.raises(ValueError):
        fit_holt([1.0, 2.0])


def test_perfect_linear_series_forecasts_the_trend_exactly():
    """A perfectly linear series has zero noise, so Holt's should recover
    the trend almost exactly and extrapolate it forward."""
    values = [float(i) for i in range(30)]  # 0, 1, 2, ..., 29
    fit = fit_holt(values)
    predicted = forecast(fit, periods_ahead=5)
    expected = np.array([30.0, 31.0, 32.0, 33.0, 34.0])
    assert predicted == pytest.approx(expected, abs=0.5)


def test_flat_series_forecasts_flat():
    values = [4.0] * 20
    fit = fit_holt(values)
    predicted = forecast(fit, periods_ahead=5)
    assert predicted == pytest.approx([4.0] * 5, abs=0.01)


def test_holt_beats_naive_on_a_clear_trend():
    """On a steadily trending series, a random-walk (naive) baseline lags
    behind by construction, while Holt's tracks the trend — this should
    show up as Holt's having lower error in the backtest."""
    rng = np.random.default_rng(42)
    values = [10.0 + 0.5 * i + rng.normal(0, 0.05) for i in range(60)]
    fit = fit_holt(values)
    result = backtest(fit, test_window=20)
    assert result["beats_naive"] is True
    assert result["holt_mae"] < result["naive_mae"]


def test_backtest_window_never_exceeds_available_history():
    values = [float(i) for i in range(5)]
    fit = fit_holt(values)
    result = backtest(fit, test_window=1000)
    assert result["window"] <= len(values) - 2
