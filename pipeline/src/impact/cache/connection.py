"""Shared SQLite connection helper.

Every metric module and the fetcher open the cache through `open_db()` so pragmas,
row factories, and path resolution stay consistent.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from impact.config import DB_PATH, SCHEMA_PATH, ensure_dirs


def open_db(path: Path | None = None) -> sqlite3.Connection:
    """Open the cache DB, applying schema on first open.

    Returns a connection with row_factory = sqlite3.Row for dict-like access.
    Foreign keys are enforced.
    """
    ensure_dirs()
    target = path or DB_PATH
    is_new = not target.exists()

    conn = sqlite3.connect(target, isolation_level=None)  # autocommit
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")

    if is_new:
        conn.executescript(SCHEMA_PATH.read_text())
    else:
        # Idempotent: running the schema again only creates missing tables/indexes.
        conn.executescript(SCHEMA_PATH.read_text())

    return conn


@contextmanager
def db_cursor(path: Path | None = None) -> Iterator[sqlite3.Cursor]:
    """Context manager yielding a cursor. Closes the connection on exit."""
    conn = open_db(path)
    try:
        yield conn.cursor()
    finally:
        conn.close()
