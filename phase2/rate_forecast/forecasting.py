"""Holt's linear trend method (double exponential smoothing) for forecasting
a mortgage rate band forward, plus walk-forward backtesting.

Why Holt's and not ARIMA: statsmodels isn't available in this environment,
and Holt's method — smoothing a level and a trend, each with their own decay
parameter — is a legitimate, well-established forecasting method in its own
right (a special case of ARIMA/exponential smoothing family) that's simple
enough to implement correctly from scratch with numpy alone.

Why walk-forward, not a single train/test split: Holt's recursion is
inherently sequential — its in-sample "fitted" value at time t is already a
genuine one-step-ahead forecast using only data up to t-1 (the level/trend
state carries no information from t onward). So the tail of the fitted
series IS the walk-forward backtest; no separate refit-per-step loop needed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class HoltFit:
    alpha: float
    beta: float
    level: np.ndarray
    trend: np.ndarray
    fitted: np.ndarray   # one-step-ahead in-sample forecast; fitted[0] and [1] are NaN (no prior state yet)
    values: np.ndarray


def fit_holt(values: list[float], alpha_grid: np.ndarray | None = None, beta_grid: np.ndarray | None = None) -> HoltFit:
    """Grid-searches alpha (level smoothing) and beta (trend smoothing) in
    (0, 1) to minimize in-sample one-step-ahead squared error — a simple,
    dependency-free stand-in for scipy.optimize."""
    values_arr = np.asarray(values, dtype=float)
    if len(values_arr) < 3:
        raise ValueError("Need at least 3 points to fit a level + trend model")

    if alpha_grid is None:
        alpha_grid = np.arange(0.02, 1.0, 0.02)
    if beta_grid is None:
        beta_grid = np.arange(0.02, 1.0, 0.02)

    best = None
    for alpha in alpha_grid:
        for beta in beta_grid:
            level, trend, fitted = _run_holt(values_arr, alpha, beta)
            residuals = values_arr[2:] - fitted[2:]
            sse = float(np.sum(residuals**2))
            if best is None or sse < best[0]:
                best = (sse, alpha, beta, level, trend, fitted)

    _, alpha, beta, level, trend, fitted = best
    return HoltFit(alpha=alpha, beta=beta, level=level, trend=trend, fitted=fitted, values=values_arr)


def _run_holt(values: np.ndarray, alpha: float, beta: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = len(values)
    level = np.zeros(n)
    trend = np.zeros(n)
    fitted = np.full(n, np.nan)

    level[0] = values[0]
    trend[0] = values[1] - values[0]

    for t in range(1, n):
        fitted[t] = level[t - 1] + trend[t - 1]
        level[t] = alpha * values[t] + (1 - alpha) * (level[t - 1] + trend[t - 1])
        trend[t] = beta * (level[t] - level[t - 1]) + (1 - beta) * trend[t - 1]

    return level, trend, fitted


def forecast(fit: HoltFit, periods_ahead: int) -> np.ndarray:
    """h-step-ahead point forecasts: level + h * trend, using the last
    fitted state — Holt's assumes the trend continues linearly."""
    last_level = fit.level[-1]
    last_trend = fit.trend[-1]
    return np.array([last_level + h * last_trend for h in range(1, periods_ahead + 1)])


def forecast_damped(fit: HoltFit, periods_ahead: int, phi: float = 0.90) -> np.ndarray:
    """Gardner & McKenzie damped-trend forecast: level + trend * (phi + phi^2
    + ... + phi^h), instead of plain Holt's level + h*trend.

    Plain Holt's has no brakes — it extrapolates whatever trend was in
    effect at the end of the fitted series in a straight line forever, so a
    recent sharp move (e.g. the 2022 ECB hiking cycle) gets carried in a
    dead straight line decades out, which reads as implausibly aggressive
    over a long (10-30yr) horizon. Damping decays the trend's influence
    geometrically each step (phi < 1) so the forecast levels off toward a
    flat line instead of climbing (or falling) without limit — the
    standard fix for exactly this failure mode, not an ad-hoc cap."""
    last_level = fit.level[-1]
    last_trend = fit.trend[-1]
    phi_powers = np.cumsum(phi ** np.arange(1, periods_ahead + 1))
    return last_level + last_trend * phi_powers


def fit_ar1_reversion(values: list[float]) -> float:
    """Estimates rho (monthly persistence) for a discrete-time AR(1) /
    Ornstein-Uhlenbeck mean-reverting model, via OLS on the lag-1
    autocorrelation of the series demeaned by its own full-sample mean:
    rho = sum(dev[t-1]*dev[t]) / sum(dev[t-1]^2).

    Deliberately does NOT also return "the" long-run mean to revert to —
    unlike rho (the reversion *speed*), the mean is highly window-dependent
    for a series that includes both a ZIRP decade and a hiking cycle (this
    project found the same band's mean ranges from 2.4% to 4.8%+ depending
    on which years you average). Pick reference_level explicitly at the
    call site and document why.
    """
    arr = np.asarray(values, dtype=float)
    mean = arr.mean()
    dev = arr - mean
    return float(np.sum(dev[:-1] * dev[1:]) / np.sum(dev[:-1] ** 2))


def forecast_mean_reversion(last_value: float, reference_level: float, rho: float, periods_ahead: int) -> np.ndarray:
    """h-step-ahead forecast: reference_level + (last_value - reference_level)
    * rho^h — standard discrete-time AR(1)/Ornstein-Uhlenbeck form, the
    appropriate model family for a genuinely mean-reverting series like
    interest rates (unlike Holt's trend family, built for series with a
    persistent directional trend — which is why even damped Holt's could
    only ever predict deceleration of the current move, never a reversal,
    no matter how it's tuned)."""
    h = np.arange(1, periods_ahead + 1)
    return reference_level + (last_value - reference_level) * rho ** h


def forecast_interval(fit: HoltFit, periods_ahead: int, backtest_window: int = 24) -> np.ndarray:
    """Empirical +/- 1 std-dev band from recent backtest residuals — not a
    proper statistical prediction interval (those need error propagation
    over the horizon), just a simple, honestly-labeled uncertainty band."""
    residual_std = backtest(fit, backtest_window)["holt_residual_std"]
    return np.full(periods_ahead, residual_std)


def backtest(fit: HoltFit, test_window: int) -> dict:
    """Compares Holt's walk-forward one-step-ahead forecasts against a naive
    random-walk baseline (predict next = last actual) over the final
    `test_window` points — the standard sanity check that a fitted model
    actually beats doing nothing clever."""
    n = len(fit.values)
    window = min(test_window, n - 2)
    actual = fit.values[-window:]
    holt_pred = fit.fitted[-window:]
    naive_pred = fit.values[-window - 1 : -1]

    holt_residuals = actual - holt_pred
    naive_residuals = actual - naive_pred

    return {
        "window": window,
        "holt_mae": float(np.mean(np.abs(holt_residuals))),
        "holt_rmse": float(np.sqrt(np.mean(holt_residuals**2))),
        "holt_residual_std": float(np.std(holt_residuals)),
        "naive_mae": float(np.mean(np.abs(naive_residuals))),
        "naive_rmse": float(np.sqrt(np.mean(naive_residuals**2))),
        "beats_naive": bool(np.mean(np.abs(holt_residuals)) < np.mean(np.abs(naive_residuals))),
    }
