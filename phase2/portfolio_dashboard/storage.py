"""SQLite-backed persistence for portfolio entries — survives browser
refreshes and app restarts, unlike the rest of the app's session_state-only
data. See core/db.py for where the file lives and its Railway caveat.
"""

from __future__ import annotations

from core.db import get_connection
from phase2.portfolio_dashboard.models import PortfolioEntry


def get_all() -> list[PortfolioEntry]:
    conn = get_connection()
    try:
        rows = conn.execute("SELECT id, data FROM portfolio_entries ORDER BY id").fetchall()
    finally:
        conn.close()
    return [PortfolioEntry.model_validate_json(data).model_copy(update={"id": row_id}) for row_id, data in rows]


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
