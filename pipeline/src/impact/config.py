"""Pipeline configuration.

Values read from environment or computed from 'now'. Validated at import time.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO_OWNER = "PostHog"
REPO_NAME = "posthog"
REPO_FULL = f"{REPO_OWNER}/{REPO_NAME}"

IMPACT_WINDOW_DAYS = int(os.environ.get("IMPACT_WINDOW_DAYS", "90"))
CO_CHANGE_WINDOW_DAYS = int(os.environ.get("CO_CHANGE_WINDOW_DAYS", "180"))

BOT_LOGIN_REGEX = (
    r"(?i)"
    r"(\[bot\]$"
    r"|^dependabot"
    r"|^github-actions"
    r"|^posthog-bot"
    r"|^renovate"
    r"|^snyk-bot"
    r"|^codecov"
    r"|^pre-commit-ci"
    r"|^imgbot"
    r"|^allcontributors"
    r"|^mendral-app$)"  # AI coding automation (Organization acct, chore/regen-only PRs)
)

# Explicit logins excluded as suspected automation even when they pass the regex above.
# Each entry gets a short reason logged to methodology.
SUSPECTED_AUTOMATION: dict[str, str] = {
    "mendral-app": (
        "GitHub Organization account (type='Organization') tied to mendral.com. "
        "All merged PRs are automated chore/regenerate/dependency-bump work. "
        "Not a human engineer."
    ),
}

PIPELINE_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = PIPELINE_ROOT / "cache"
OUT_DIR = PIPELINE_ROOT / "out"
DB_PATH = CACHE_DIR / "github.db"
SCHEMA_PATH = PIPELINE_ROOT / "src" / "impact" / "cache" / "schema.sql"
DATA_JSON_PATH = OUT_DIR / "data.json"
DATA_SCHEMA_PATH = PIPELINE_ROOT / "schemas" / "data_schema.json"


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    @property
    def days(self) -> int:
        return (self.end - self.start).days


def get_impact_window(now: datetime | None = None) -> Window:
    """Impact window: [now - IMPACT_WINDOW_DAYS, now]."""
    end = now or datetime.now(UTC)
    start = end - timedelta(days=IMPACT_WINDOW_DAYS)
    return Window(start=start, end=end)


def get_co_change_window(now: datetime | None = None) -> Window:
    """Co-change graph window: [now - CO_CHANGE_WINDOW_DAYS, now]."""
    end = now or datetime.now(UTC)
    start = end - timedelta(days=CO_CHANGE_WINDOW_DAYS)
    return Window(start=start, end=end)


def get_github_token() -> str:
    """Source a GitHub token from env, falling back to `gh auth token`.

    Raises RuntimeError if neither is available — the pipeline cannot run without it.
    """
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token

    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        token = result.stdout.strip()
        if token:
            return token
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
        pass

    raise RuntimeError(
        "No GitHub token available. Set GITHUB_TOKEN or run `gh auth login` first."
    )


def ensure_dirs() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
