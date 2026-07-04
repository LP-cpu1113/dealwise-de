"""Data model for a single monthly mortgage rate observation."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class RatePoint(BaseModel):
    month: date          # first of the month
    term_band: str        # "Variable / up to 1 year", "1-5 years", "5-10 years", "Over 10 years"
    rate: float            # effective annual rate, e.g. 0.0378
