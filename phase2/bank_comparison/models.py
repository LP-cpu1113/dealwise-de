"""Data model for a single bank's published mortgage rate example."""

from __future__ import annotations

from pydantic import BaseModel


class BankRate(BaseModel):
    bank: str
    term_label: str       # as published, e.g. "10 Jahre" or "6-10 Jahre" — terms aren't uniform across banks
    sollzins: float        # nominal rate, e.g. 0.0381
    effective_rate: float  # effektiver Jahreszins (APR-equivalent), e.g. 0.0388
    conditions: str        # loan amount / LTV / security notes, human-readable
    source_url: str
