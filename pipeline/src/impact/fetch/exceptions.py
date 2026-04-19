"""Specific exceptions raised by the fetch layer.

Callers distinguish between transient-retry-able and permanent failures by catching these.
Bare `except` is forbidden by engineering standards; every handler targets these classes.
"""

from __future__ import annotations


class GraphQLError(Exception):
    """Raised when the GraphQL response body contains an `errors` array.

    These are application-level errors returned by GitHub (e.g. bad query, not-found),
    not transport errors. Not retried automatically.
    """


class GraphQLHTTPError(Exception):
    """Raised for non-2xx HTTP responses that are not rate-limit-related.

    Wraps the status code and a truncated body for debuggability.
    """

    def __init__(self, status_code: int, body: str) -> None:
        self.status_code = status_code
        self.body = body
        super().__init__(f"GraphQL HTTP {status_code}: {body[:200]}")


class GraphQLRateLimited(Exception):
    """Raised when GitHub signals rate-limit exhaustion.

    Carries the recommended wait time (seconds) so the retry layer can honor it.
    """

    def __init__(self, retry_after_seconds: float, reason: str) -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"Rate limited ({reason}); retry after {retry_after_seconds:.0f}s")


class RESTHTTPError(Exception):
    """Raised for non-2xx HTTP responses from the REST client (excluding rate-limit)."""

    def __init__(self, status_code: int, body: str) -> None:
        self.status_code = status_code
        self.body = body
        super().__init__(f"REST HTTP {status_code}: {body[:200]}")
