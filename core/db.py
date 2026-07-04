"""SQLite connection for DealWise's persistent storage (currently: the
portfolio — see phase2/portfolio_dashboard/storage.py).

Local file at data/dealwise.db by default (gitignored), overridable via the
DEALWISE_DB_PATH env var. On Railway (railway.toml) this filesystem is
ephemeral across deploys/restarts unless a Railway Volume is mounted at the
same path — this module doesn't know or manage that, it just opens whatever
path it's given.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("DEALWISE_DB_PATH", "data/dealwise.db"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL
)
"""


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(_SCHEMA)
    return conn
