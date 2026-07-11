"""Data model for one year of a multi-year Anlage V (rental income) projection."""

from __future__ import annotations

from pydantic import BaseModel


class AnlageVYear(BaseModel):
    year: int                    # 1-indexed, year 1 = the purchase year
    rental_income: float
    afa: float                   # building depreciation (Werbungskosten)
    mortgage_interest: float     # this year's interest portion of the annuity payment
    hausgeld: float              # landlord's non-recoverable share only — see projection.py's docstring
    insurance: float
    taxable_result: float        # rental_income - all deductions; negative = tax loss
    tax_impact: float            # taxable_result * marginal_tax_rate; negative = tax refund
