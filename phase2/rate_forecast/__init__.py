"""Phase 2 — Mortgage Rate Forecast.

Time-series forecasting on the real MFI-Zinsstatistik monthly series
(phase2/mortgage_rates/fetcher.py) using Holt's linear trend (double
exponential smoothing) method, with walk-forward backtesting against a
naive random-walk baseline — see forecasting.py.

Deliberately scoped to the 2003-present MFI series only, not the full
1967-2026 chart: the pre-2003 series (historical_1967.py) has two internal
methodology breaks and a different definition per band, which would make a
single fitted trend model meaningless across the seam.
"""
