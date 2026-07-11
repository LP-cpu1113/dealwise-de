"""SQLite-backed persistence for portfolio entries — survives browser
refreshes and app restarts, unlike the rest of the app's session_state-only
data. See core/db.py for where the file lives and its Railway caveat.
"""

from __future__ import annotations

from pydantic import ValidationError

from core.db import get_connection
from phase2.portfolio_dashboard.models import PortfolioEntry


def get_all() -> list[PortfolioEntry]:
    conn = get_connection()
    try:
        rows = conn.execute("SELECT id, data FROM portfolio_entries ORDER BY id").fetchall()
    finally:
        conn.close()

    entries = []
    for row_id, data in rows:
        try:
            entries.append(PortfolioEntry.model_validate_json(data).model_copy(update={"id": row_id}))
        except ValidationError:
            # A field was added/removed to DealAnalysisResult/ListingData
            # since this row was saved (real precedent: hausgeld_net_monthly
            # was added mid-session, 2026-07-08) — one stale row shouldn't
            # take down the whole comparison page. Skipped, not crashed on;
            # the underlying analysis is stale anyway once the model changes.
            continue
    return entries


def add(entry: PortfolioEntry) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO portfolio_entries (data) VALUES (?)",
            (entry.model_dump_json(exclude={"id"}),),
        )
        conn.commit()
    finally:
        conn.close()


def remove(entry_id: int) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM portfolio_entries WHERE id = ?", (entry_id,))
        conn.commit()
    finally:
        conn.close()
