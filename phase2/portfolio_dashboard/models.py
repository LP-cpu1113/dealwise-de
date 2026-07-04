"""Data model for one saved property in the portfolio."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from core.models import DealAnalysisResult, ListingData


class PortfolioEntry(BaseModel):
    id: int | None = None              # assigned by storage.py on insert; None before saving
    label: str                        # user-chosen name, e.g. "Berlin Schöneberg"
    added_at: datetime
    listing: ListingData
    deal_analysis: DealAnalysisResult
