"""CLI entry point: orchestrates fetch -> compute -> validate -> emit."""

from __future__ import annotations

import sys

import click
from rich.console import Console

console = Console()


@click.group()
def main() -> None:
    """PostHog engineer-impact pipeline."""


@main.command()
def fetch() -> None:
    """Pull raw GitHub data into the SQLite cache. Idempotent."""
    from impact.fetch.runner import run_fetch

    run_fetch()


@main.command()
def compute() -> None:
    """Run all five metric modules against the cache and write pipeline/out/data.json."""
    from impact.transform.assemble import assemble_data_json

    assemble_data_json()


@main.command()
def validate() -> None:
    """Validate data.json against the schema + run sanity checks. Print top-5 for eyeball."""
    from impact.transform.validate import validate_and_report

    ok = validate_and_report()
    sys.exit(0 if ok else 1)


@main.command()
@click.option("--metric", type=click.Choice(["leverage", "blast", "judgment", "gravity", "review_capital"]))
def audit(metric: str | None) -> None:
    """Print the top 5 for a single metric with concrete exemplars (audit checkpoint)."""
    from impact.transform.audit import audit_metric

    audit_metric(metric)


@main.command("audit-fetch")
def audit_fetch() -> None:
    """Print PR/review/author counts + date range + top 5 authors (Stage 1 post-fetch audit)."""
    from impact.transform.audit import audit_fetch as _audit_fetch

    _audit_fetch()


@main.command("audit-engineers")
def audit_engineers() -> None:
    """Print identification breakdown + bot exclusions + top 10 by PR count."""
    from impact.transform.audit import audit_engineer_identification

    audit_engineer_identification()


if __name__ == "__main__":
    main()
