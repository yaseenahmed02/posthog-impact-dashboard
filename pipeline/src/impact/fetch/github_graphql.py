"""GitHub GraphQL v4 client with SQLite-backed response caching.

The client is write-through: every response is persisted to the `gql_cache` table keyed
by SHA256(query + canonical JSON(variables)). A second invocation with identical inputs
returns the cached payload without hitting the network.

Retries on transient failures (5xx, connection errors, rate-limit exhaustion) use
tenacity with exponential backoff. 429/secondary-rate-limit responses honor
`Retry-After`. The module raises specific exceptions so callers can differentiate
between application-level GraphQL errors and transport failures.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
from tenacity import (
    RetryError,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from impact.fetch.exceptions import (
    GraphQLError,
    GraphQLHTTPError,
    GraphQLRateLimited,
)

logger = logging.getLogger(__name__)

GITHUB_GRAPHQL_ENDPOINT = "https://api.github.com/graphql"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_RETRY_ATTEMPTS = 6
RATE_LIMIT_SAFETY_FLOOR = 100  # sleep until reset if remaining drops below this
USER_AGENT = "posthog-impact-pipeline/0.1"


def _hash_request(query: str, variables: dict[str, Any]) -> str:
    """Stable SHA256 of a (query, variables) pair for cache keying."""
    canonical = json.dumps(variables, sort_keys=True, separators=(",", ":"))
    payload = f"{query}\n---\n{canonical}".encode()
    return hashlib.sha256(payload).hexdigest()


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _walk(payload: dict[str, Any], path: str) -> Any:
    """Walk a dotted path through nested dicts.

    Example: _walk(resp, "data.search.nodes") -> resp["data"]["search"]["nodes"].
    Raises KeyError with the failing segment if the path is invalid.
    """
    cursor: Any = payload
    for segment in path.split("."):
        if not isinstance(cursor, dict) or segment not in cursor:
            raise KeyError(f"Path segment '{segment}' not found while walking '{path}'")
        cursor = cursor[segment]
    return cursor


class GitHubGraphQL:
    """Authenticated GraphQL client with caching, retries, and rate-limit awareness.

    Args:
        token: GitHub personal-access or fine-grained token.
        cache_conn: Open SQLite connection for the `gql_cache` table.
        http_client: Optional pre-configured httpx.Client (used by tests to inject a
            MockTransport). Defaults to a fresh client with a 30s timeout.
    """

    def __init__(
        self,
        token: str,
        cache_conn: sqlite3.Connection,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not token:
            raise ValueError("GitHubGraphQL requires a non-empty token")
        self._token = token
        self._cache = cache_conn
        self._client = http_client or httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)

    def close(self) -> None:
        """Close the underlying HTTP client. Safe to call multiple times."""
        self._client.close()

    def query(self, q: str, variables: dict[str, Any]) -> dict[str, Any]:
        """Execute a GraphQL query, returning the `data` block.

        On cache hit the cached response is returned untouched. On cache miss the
        request is POSTed to GitHub, persisted, and returned.

        Args:
            q: The GraphQL document.
            variables: Variables bound to the query.

        Returns:
            The `data` subtree of the GraphQL response (never the full envelope).

        Raises:
            GraphQLError: Response body contained `errors`.
            GraphQLRateLimited: Retries exhausted against rate-limit responses.
            GraphQLHTTPError: Non-2xx status that is not rate-limit.
        """
        key = _hash_request(q, variables)
        cached = self._load_cached(key)
        if cached is not None:
            return cached["data"]

        body = self._post_with_retry(q, variables)
        self._store_cached(key, q, variables, body)
        return body["data"]

    def paginate(
        self,
        q: str,
        variables: dict[str, Any],
        path_to_nodes: str,
        path_to_pageinfo: str,
    ) -> Iterator[dict[str, Any]]:
        """Yield nodes from a cursor-paginated connection.

        `variables` must contain an `after` key (initial value `None`). The generator
        drives the cursor forward until `hasNextPage` is false.

        Args:
            q: GraphQL document with `$after: String` variable.
            variables: Initial variables (must include `after`).
            path_to_nodes: Dotted path from the `data` root to a list of nodes.
            path_to_pageinfo: Dotted path to the `pageInfo` dict (`hasNextPage`, `endCursor`).
        """
        cursor_vars = dict(variables)
        while True:
            data = self.query(q, cursor_vars)
            nodes = _walk({"data": data}, f"data.{path_to_nodes}") or []
            yield from nodes
            page_info = _walk({"data": data}, f"data.{path_to_pageinfo}")
            if not page_info.get("hasNextPage"):
                return
            cursor_vars = {**cursor_vars, "after": page_info["endCursor"]}

    # -------------- internal helpers --------------

    def _load_cached(self, key: str) -> dict[str, Any] | None:
        row = self._cache.execute(
            "SELECT response_json FROM gql_cache WHERE query_hash = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row["response_json"])
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("Corrupt gql_cache row for key %s: %s — refetching", key, exc)
            return None

    def _store_cached(
        self, key: str, query: str, variables: dict[str, Any], body: dict[str, Any]
    ) -> None:
        self._cache.execute(
            "INSERT OR REPLACE INTO gql_cache "
            "(query_hash, query, variables_json, response_json, fetched_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                key,
                query,
                json.dumps(variables, sort_keys=True),
                json.dumps(body),
                _now_iso(),
            ),
        )

    def _post_with_retry(self, q: str, variables: dict[str, Any]) -> dict[str, Any]:
        """Post with tenacity retry wrapping. Unwraps RetryError into the last cause."""
        try:
            return self._post_once(q, variables)
        except RetryError as exc:
            cause = exc.last_attempt.exception()
            if cause is not None:
                raise cause from exc
            raise

    @retry(
        reraise=True,
        stop=stop_after_attempt(MAX_RETRY_ATTEMPTS),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        retry=retry_if_exception_type((GraphQLRateLimited, GraphQLHTTPError, httpx.TransportError)),
    )
    def _post_once(self, q: str, variables: dict[str, Any]) -> dict[str, Any]:
        """Single HTTP attempt. Raises retry-able errors to let tenacity handle them."""
        response = self._client.post(
            GITHUB_GRAPHQL_ENDPOINT,
            headers={
                "Authorization": f"Bearer {self._token}",
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
            json={"query": q, "variables": variables},
        )
        self._raise_for_rate_limit(response)
        self._raise_for_http(response)

        body = response.json()
        if "errors" in body and body["errors"]:
            raise GraphQLError(f"GraphQL errors: {body['errors']}")
        self._honor_remaining_budget(body)
        return body

    @staticmethod
    def _raise_for_rate_limit(response: httpx.Response) -> None:
        remaining = response.headers.get("x-ratelimit-remaining")
        status = response.status_code
        if status == 429 or (status == 403 and remaining == "0"):
            retry_after = float(response.headers.get("retry-after", "30"))
            raise GraphQLRateLimited(retry_after, reason=f"HTTP {status}")

    @staticmethod
    def _raise_for_http(response: httpx.Response) -> None:
        if 500 <= response.status_code < 600:
            raise GraphQLHTTPError(response.status_code, response.text)
        if response.status_code >= 400:
            # 4xx (excluding 429/403-ratelimit handled above) is non-retry-able
            raise GraphQLHTTPError(response.status_code, response.text)

    @staticmethod
    def _honor_remaining_budget(body: dict[str, Any]) -> None:
        """Sleep until reset if the query's rateLimit block shows low remaining budget."""
        rate = body.get("data", {}).get("rateLimit") if isinstance(body.get("data"), dict) else None
        if not rate:
            return
        remaining = rate.get("remaining", 5000)
        if remaining >= RATE_LIMIT_SAFETY_FLOOR:
            return
        reset_at = rate.get("resetAt")
        if not reset_at:
            return
        try:
            reset_dt = datetime.fromisoformat(reset_at.replace("Z", "+00:00"))
        except ValueError:
            return
        wait = max(0.0, (reset_dt - datetime.now(UTC)).total_seconds())
        if wait > 0:
            logger.warning("Budget low (%s remaining); sleeping %.1fs", remaining, wait)
            time.sleep(wait)
