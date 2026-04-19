"""Reuse the `gql_cache` table for REST responses by prefixing the key with 'REST:'.

Avoids a schema change while giving REST callers the same idempotency GraphQL gets.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

REST_KEY_PREFIX = "REST:"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _key_for(url: str, params: dict[str, Any] | None) -> str:
    canonical = json.dumps(params or {}, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{url}\n{canonical}".encode()).hexdigest()
    return f"{REST_KEY_PREFIX}{digest}"


def load_rest_cached(
    conn: sqlite3.Connection, url: str, params: dict[str, Any] | None
) -> Any | None:
    """Return a cached REST response body or None on cache miss."""
    key = _key_for(url, params)
    row = conn.execute(
        "SELECT response_json FROM gql_cache WHERE query_hash = ?", (key,)
    ).fetchone()
    if row is None:
        return None
    try:
        return json.loads(row["response_json"])
    except (json.JSONDecodeError, TypeError):
        return None


def store_rest_cached(
    conn: sqlite3.Connection,
    url: str,
    params: dict[str, Any] | None,
    body: Any,
) -> None:
    """Persist a REST response body keyed by (url, params)."""
    key = _key_for(url, params)
    conn.execute(
        "INSERT OR REPLACE INTO gql_cache "
        "(query_hash, query, variables_json, response_json, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            key,
            url,
            json.dumps(params or {}, sort_keys=True),
            json.dumps(body),
            _now_iso(),
        ),
    )
