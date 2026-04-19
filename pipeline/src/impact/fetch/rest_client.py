"""Thin REST client for GitHub endpoints GraphQL can't expose cleanly.

Primary caller: `fetch_org_members` for `/orgs/PostHog/members`. The REST API also
backs per-commit file-list fallback when GraphQL's `changedFilesIfAvailable` is null.

Retries mirror the GraphQL client: 3 attempts, exponential backoff, respect
`Retry-After` on 429/secondary-rate-limit.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx
from tenacity import (
    RetryError,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from impact.config import REPO_OWNER
from impact.fetch.exceptions import GraphQLRateLimited, RESTHTTPError

logger = logging.getLogger(__name__)

GITHUB_REST_BASE = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_RETRY_ATTEMPTS = 6
PER_PAGE_MAX = 100
USER_AGENT = "posthog-impact-pipeline/0.1"

# `<https://api.github.com/...?page=2>; rel="next"`
_LINK_NEXT_PATTERN = re.compile(r"<([^>]+)>;\s*rel=\"next\"")


def fetch_org_members(
    token: str, *, org: str = REPO_OWNER, http_client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    """Fetch all public members of a GitHub organization.

    Follows `Link: rel="next"` headers for pagination. Returns each member as a raw
    dict (at minimum containing `login`).

    Args:
        token: GitHub token with `read:org` or sufficient scope to list public members.
        org: Organization login. Defaults to `PostHog`.
        http_client: Optional httpx.Client for injection in tests.

    Returns:
        List of member dicts. Empty list if the org has no public members.

    Raises:
        RESTHTTPError: Non-2xx response that is not rate-limit.
        GraphQLRateLimited: Retries exhausted against 429/secondary-rate-limit.
    """
    client = http_client or httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
    owns_client = http_client is None
    try:
        return _paginate_link(
            client=client,
            token=token,
            url=f"{GITHUB_REST_BASE}/orgs/{org}/members",
            params={"per_page": PER_PAGE_MAX},
        )
    finally:
        if owns_client:
            client.close()


def fetch_commit_files(
    token: str, *, sha: str, http_client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    """Fetch the `files` array for a single commit via REST.

    Used as a fallback when GraphQL returns null for `changedFilesIfAvailable`.

    Args:
        token: GitHub token.
        sha: Commit SHA (full or abbreviated).
        http_client: Optional httpx.Client for injection.

    Returns:
        List of file dicts as returned by GitHub (`filename`, `additions`, `deletions`, ...).
    """
    client = http_client or httpx.Client(timeout=DEFAULT_TIMEOUT_SECONDS)
    owns_client = http_client is None
    try:
        body = _get_once(
            client=client,
            token=token,
            url=f"{GITHUB_REST_BASE}/repos/{REPO_OWNER}/posthog/commits/{sha}",
            params=None,
        )
        return list(body.get("files", []))
    finally:
        if owns_client:
            client.close()


def _paginate_link(
    *,
    client: httpx.Client,
    token: str,
    url: str,
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    """Walk `Link: rel=next` pagination, collecting list results into one flat list."""
    collected: list[dict[str, Any]] = []
    next_url: str | None = url
    next_params: dict[str, Any] | None = params
    while next_url is not None:
        body, headers = _get_with_headers(client=client, token=token, url=next_url, params=next_params)
        if isinstance(body, list):
            collected.extend(body)
        next_url = _parse_next_link(headers.get("link", ""))
        next_params = None  # next_url carries cursor already
    return collected


def _parse_next_link(link_header: str) -> str | None:
    match = _LINK_NEXT_PATTERN.search(link_header)
    return match.group(1) if match else None


def _get_with_headers(
    *,
    client: httpx.Client,
    token: str,
    url: str,
    params: dict[str, Any] | None,
) -> tuple[Any, httpx.Headers]:
    """Single GET returning (body, headers). Wrapped by retry for the paginator."""
    try:
        return _get_with_retry(client=client, token=token, url=url, params=params)
    except RetryError as exc:
        cause = exc.last_attempt.exception()
        if cause is not None:
            raise cause from exc
        raise


@retry(
    reraise=True,
    stop=stop_after_attempt(MAX_RETRY_ATTEMPTS),
    wait=wait_exponential(multiplier=1, min=1, max=30),
    retry=retry_if_exception_type((GraphQLRateLimited, RESTHTTPError, httpx.TransportError)),
)
def _get_with_retry(
    *,
    client: httpx.Client,
    token: str,
    url: str,
    params: dict[str, Any] | None,
) -> tuple[Any, httpx.Headers]:
    response = client.get(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        params=params,
    )
    _raise_for_rate_limit(response)
    if 500 <= response.status_code < 600 or response.status_code >= 400:
        raise RESTHTTPError(response.status_code, response.text)
    return response.json(), response.headers


def _get_once(
    *,
    client: httpx.Client,
    token: str,
    url: str,
    params: dict[str, Any] | None,
) -> Any:
    body, _ = _get_with_headers(client=client, token=token, url=url, params=params)
    return body


def _raise_for_rate_limit(response: httpx.Response) -> None:
    remaining = response.headers.get("x-ratelimit-remaining")
    status = response.status_code
    if status == 429 or (status == 403 and remaining == "0"):
        retry_after = float(response.headers.get("retry-after", "30"))
        raise GraphQLRateLimited(retry_after, reason=f"REST HTTP {status}")
