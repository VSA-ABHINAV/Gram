"""Local SQLite history storage for Gram.

Storage: %APPDATA%\\Gram\\history.db (PLAN.md Section 10).
Disabled by default for privacy. Only records if config.history_enabled is True.
User-clearable at any time.

Owner: M3 — Settings & Storage.
"""

from __future__ import annotations

import pathlib
import sqlite3
import time
from dataclasses import dataclass

from gram import config as cfg


def get_history_db_path() -> pathlib.Path:
    """Return path to history.db."""
    return cfg.get_app_data_dir() / "history.db"


@dataclass(frozen=True)
class HistoryEntry:
    """A single record in the transformation history."""

    id: int | None
    timestamp: float
    mode: str  # "fix" or "refine"
    original_text: str
    result_text: str
    process_name: str
    char_count: int
    elapsed_ms: float

    @property
    def formatted_time(self) -> str:
        """Human-readable date/time string."""
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.timestamp))


def init_db(db_path: pathlib.Path | None = None) -> None:
    """Create the history table and indexes if they do not exist."""
    path = db_path or get_history_db_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    with sqlite3.connect(str(path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                mode TEXT NOT NULL,
                original_text TEXT NOT NULL,
                result_text TEXT NOT NULL,
                process_name TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                elapsed_ms REAL NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_history_time ON history(timestamp DESC)")
        conn.commit()


def add_entry(
    mode: str,
    original_text: str,
    result_text: str,
    process_name: str,
    char_count: int,
    elapsed_ms: float,
    *,
    db_path: pathlib.Path | None = None,
) -> None:
    """Insert a new history entry if history is enabled in config."""
    path = db_path or get_history_db_path()
    init_db(path)
    with sqlite3.connect(str(path)) as conn:
        conn.execute(
            """
            INSERT INTO history (timestamp, mode, original_text, result_text, process_name, char_count, elapsed_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                time.time(),
                mode,
                original_text,
                result_text,
                process_name,
                char_count,
                elapsed_ms,
            ),
        )
        conn.commit()


def get_entries(
    limit: int = 50,
    offset: int = 0,
    *,
    db_path: pathlib.Path | None = None,
) -> list[HistoryEntry]:
    """Retrieve recent history entries in reverse chronological order."""
    path = db_path or get_history_db_path()
    if not path.exists():
        return []
    with sqlite3.connect(str(path)) as conn:
        cursor = conn.execute(
            """
            SELECT id, timestamp, mode, original_text, result_text, process_name, char_count, elapsed_ms
            FROM history
            ORDER BY timestamp DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
        rows = cursor.fetchall()
        return [
            HistoryEntry(
                id=r[0],
                timestamp=r[1],
                mode=r[2],
                original_text=r[3],
                result_text=r[4],
                process_name=r[5],
                char_count=r[6],
                elapsed_ms=r[7],
            )
            for r in rows
        ]


def clear_history(*, db_path: pathlib.Path | None = None) -> None:
    """Delete all records from history."""
    path = db_path or get_history_db_path()
    if not path.exists():
        return
    with sqlite3.connect(str(path)) as conn:
        conn.execute("DELETE FROM history")
        conn.commit()


def get_history_count(*, db_path: pathlib.Path | None = None) -> int:
    """Return total number of history records."""
    path = db_path or get_history_db_path()
    if not path.exists():
        return 0
    with sqlite3.connect(str(path)) as conn:
        cursor = conn.execute("SELECT COUNT(*) FROM history")
        row = cursor.fetchone()
        return row[0] if row else 0
