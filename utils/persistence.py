"""Disk-backed form state — survives a server restart, unlike plain
st.session_state (which lives only in server memory and is wiped whenever
the process restarts, e.g. after deploying a code change).

Only the raw widget values are persisted here (Step 1/2's in-progress
form fields) — not the computed results (BuyingPowerResult etc.), which
already live in st.session_state for the duration of one session via
utils/session_state.py and don't need cross-restart durability the same
way a half-filled form does.
"""

from __future__ import annotations

import json

from core.db import get_connection

_SCHEMA = """
CREATE TABLE IF NOT EXISTS form_state (
    page_key TEXT PRIMARY KEY,
    data TEXT NOT NULL
)
"""


def save_form_state(page_key: str, values: dict) -> None:
    conn = get_connection()
    try:
        conn.execute(_SCHEMA)
        conn.execute(
            "INSERT INTO form_state (page_key, data) VALUES (?, ?) "
            "ON CONFLICT(page_key) DO UPDATE SET data = excluded.data",
            (page_key, json.dumps(values)),
        )
        conn.commit()
    finally:
        conn.close()


def load_form_state(page_key: str) -> dict:
    conn = get_connection()
    try:
        conn.execute(_SCHEMA)
        row = conn.execute("SELECT data FROM form_state WHERE page_key = ?", (page_key,)).fetchone()
        return json.loads(row[0]) if row else {}
    finally:
        conn.close()
