"""Data model for a single historical rent observation."""

from __future__ import annotations

from pydantic import BaseModel


class RentHistoryPoint(BaseModel):
    year: int
    eur_per_sqm: float   # average Mietspiegelmiete for that year
