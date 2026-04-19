"""data.json validation + top-5 eyeball report.

Called by `impact validate`. Runs JSON Schema check + sanity checks + prints the top 5
composite ranking in terminal form for the mandatory pre-UI eyeball checkpoint.
"""

from __future__ import annotations

import json
from typing import Any

from jsonschema import Draft202012Validator
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from impact.config import DATA_JSON_PATH, DATA_SCHEMA_PATH
from impact.metrics import ALL_DIMENSIONS
from impact.transform.glossary import DIMENSION_LABELS

console = Console()


def validate_and_report() -> bool:
    """Validate data.json against the schema and print the pre-UI eyeball report.

    Returns True on success, False on any validation or sanity failure.
    """
    if not DATA_JSON_PATH.exists():
        console.print(f"[red]data.json not found at {DATA_JSON_PATH}. Run 'impact compute' first.[/red]")
        return False

    data = json.loads(DATA_JSON_PATH.read_text())

    if not _validate_schema(data):
        return False

    sanity = _sanity_checks(data)
    _print_sanity_summary(sanity)
    _print_top5(data)

    if not sanity["all_passed"]:
        return False

    console.print(
        Panel.fit(
            "[bold]Review above and approve or reject the ranking.[/bold]\n"
            "If any of the top 5 look wrong — signature PR is noise, ranking flips expectation — "
            "stop here and iterate on the metric formulas. The cache makes re-computes fast.\n"
            "Only proceed to dashboard work (make emit → UI) after explicit approval.",
            title="Pre-UI checkpoint",
            border_style="yellow",
        )
    )
    return True


def _validate_schema(data: dict[str, Any]) -> bool:
    schema = json.loads(DATA_SCHEMA_PATH.read_text())
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: e.path)
    if not errors:
        console.print("[green]✓ data.json passes JSON Schema validation[/green]")
        return True

    console.print(f"[red]⛔ {len(errors)} schema validation error(s):[/red]")
    for err in errors[:20]:
        path = "/".join(str(p) for p in err.absolute_path)
        console.print(f"  [red]{path or '<root>'}: {err.message}[/red]")
    if len(errors) > 20:
        console.print(f"  [dim]... ({len(errors) - 20} more)[/dim]")
    return False


def _sanity_checks(data: dict[str, Any]) -> dict[str, Any]:
    engineers = data["engineers"]
    checks: list[tuple[str, bool, str]] = []

    checks.append(("≥20 engineers ranked", len(engineers) >= 20, f"got {len(engineers)}"))

    all_five_dims = all(
        all(dim in eng["scores"] for dim in ALL_DIMENSIONS) for eng in engineers
    )
    checks.append(("every engineer has all 5 dimension scores", all_five_dims, ""))

    for dim in ALL_DIMENSIONS:
        pcts = [eng["scores"][dim]["percentile"] for eng in engineers]
        mean_pct = sum(pcts) / len(pcts) if pcts else 0.0
        in_band = 40.0 <= mean_pct <= 60.0
        checks.append(
            (f"{DIMENSION_LABELS[dim]} percentile mean in [40, 60]", in_band, f"mean={mean_pct:.1f}")
        )

    sorted_eng = sorted(engineers, key=lambda e: e["composite_percentile"], reverse=True)
    median_composite = sorted_eng[len(sorted_eng) // 2]["composite_percentile"]
    top5_above_median = all(e["composite_percentile"] > median_composite for e in sorted_eng[:5])
    checks.append(
        ("top 5 composite scores all > median", top5_above_median,
         f"median={median_composite:.1f}, top5 min={sorted_eng[4]['composite_percentile']:.1f}")
    )

    scatter = data["scatter"]
    quadrant_dist = {q: 0 for q in ("quiet_multiplier", "force_multiplier", "heads_down_shipper", "noise")}
    for p in scatter:
        quadrant_dist[p["quadrant"]] = quadrant_dist.get(p["quadrant"], 0) + 1
    no_empty_quadrant = all(count > 0 for count in quadrant_dist.values())
    checks.append(
        ("scatter has points in all 4 quadrants", no_empty_quadrant, str(quadrant_dist))
    )

    window_days = data["meta"]["window_days"]
    checks.append(("window_days == 90", window_days == 90, f"got {window_days}"))

    return {
        "checks": checks,
        "all_passed": all(ok for _, ok, _ in checks),
    }


def _print_sanity_summary(sanity: dict[str, Any]) -> None:
    table = Table(title="Sanity checks", show_header=True)
    table.add_column("check")
    table.add_column("result")
    table.add_column("detail", style="dim")
    for name, ok, detail in sanity["checks"]:
        mark = "[green]✓[/green]" if ok else "[red]✗[/red]"
        table.add_row(name, mark, detail)
    console.print(table)


def _print_top5(data: dict[str, Any]) -> None:
    top5_logins = data["top5"]
    engineers_by_login = {e["login"]: e for e in data["engineers"]}

    console.print("\n[bold underline]Top 5 composite ranking[/bold underline]")

    for rank, login in enumerate(top5_logins, start=1):
        eng = engineers_by_login[login]
        _print_engineer_summary(rank, eng)


def _print_engineer_summary(rank: int, eng: dict[str, Any]) -> None:
    console.print(
        f"\n[bold]#{rank} @{eng['login']}[/bold] — "
        f"composite [bold cyan]{eng['composite_percentile']:.1f}[/bold cyan]"
        f" — {eng['thesis']}"
    )
    if eng.get("composite_confidence_note"):
        console.print(f"  [dim]{eng['composite_confidence_note']}[/dim]")

    bar_table = Table(show_header=False, box=None, padding=(0, 1, 0, 1))
    bar_table.add_column("dim", style="dim")
    bar_table.add_column("bar")
    bar_table.add_column("pct", justify="right")
    bar_table.add_column("conf", style="dim")
    for dim in ALL_DIMENSIONS:
        s = eng["scores"][dim]
        pct = s["percentile"]
        bar = _render_bar(pct)
        bar_table.add_row(
            DIMENSION_LABELS[dim],
            bar,
            f"{pct:.0f}",
            s["confidence"],
        )
    console.print(bar_table)

    exemplars: list[str] = []
    for dim in ALL_DIMENSIONS:
        for ex in eng["scores"][dim]["exemplars"][:1]:
            exemplars.append(f"  [dim]{DIMENSION_LABELS[dim]}:[/dim] {ex['label']}")
    if exemplars:
        console.print("\n".join(exemplars[:3]))


def _render_bar(percentile: float, width: int = 30) -> str:
    filled = int(round(percentile / 100 * width))
    return "█" * filled + "░" * (width - filled)
