"""Display formatting helpers shared across pages."""

from __future__ import annotations


def format_currency(value: float, currency: str = "€") -> str:
    """E.g. 450000.0 -> "450.000 €" (German thousands separator)."""
    return f"{value:,.0f}".replace(",", ".") + f" {currency}"


def format_percentage(value: float, decimals: int = 1) -> str:
    """E.g. 0.035 -> "3.5%"."""
    return f"{value * 100:.{decimals}f}%"


def format_sqm(value: float) -> str:
    """E.g. 78.5 -> "78.5 m²"."""
    return f"{value:.1f} m²"
