"""Orchestrator: metric modules -> data.json.

Main-thread responsibility. Pulls each metric's raw scores, percentile-ranks across
the cohort, computes composite + quadrant + thesis, and writes data.json.

Review Capital runs last because it consumes Blast's percentiles.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from datetime import UTC, datetime

import numpy as np
from rich.console import Console

from impact.cache.connection import open_db
from impact.config import (
    CO_CHANGE_WINDOW_DAYS,
    DATA_JSON_PATH,
    IMPACT_WINDOW_DAYS,
    REPO_FULL,
    Window,
    get_impact_window,
)
from impact.engineers import identification_report, identify_cohort
from impact.metrics import (
    ALL_DIMENSIONS,
    Confidence,
    MetricBundle,
    confidence_for_blast,
    confidence_for_gravity,
    confidence_for_judgment,
    confidence_for_leverage,
    confidence_for_review_capital,
    reason_for_confidence,
)
from impact.transform.glossary import (
    DIMENSION_FORMULA_STRINGS,
    DIMENSION_LABELS,
    DIMENSION_ONE_LINERS,
    DIMENSION_SIGNAL_DESCRIPTIONS,
    QUADRANT_DEFINITIONS,
    V2_SIGNALS,
    WHATS_MISSING,
)
from impact.transform.percentile import composite_percentile, percentile_ranks
from impact.transform.thesis import (
    assign_quadrant,
    peak_dimension,
    thesis_definition,
    thesis_phrase,
)

console = Console()


def assemble_data_json() -> dict:
    """Run the full compute pipeline and write data.json. Returns the emitted dict."""
    window = get_impact_window()
    console.print(f"[bold]Assembling data.json[/bold] — window {window.start.date()} → {window.end.date()}")

    conn = open_db()
    _run_revert_detection(conn, window)

    identities = identify_cohort(conn, window)
    if not identities:
        raise RuntimeError("identify_cohort returned no engineers — cohort is empty")
    logins = [i.login for i in identities]
    console.print(f"  cohort: {len(logins)} engineers")

    bundles = _compute_base_metrics(conn, window, logins)
    percentile_by_dim = {
        name: dict(zip(logins, percentile_ranks([r.raw_score for r in bundle.results]), strict=True))
        for name, bundle in bundles.items()
    }

    rc_bundle = _compute_review_capital(conn, window, logins, percentile_by_dim["blast"])
    bundles["review_capital"] = rc_bundle
    percentile_by_dim["review_capital"] = dict(
        zip(logins, percentile_ranks([r.raw_score for r in rc_bundle.results]), strict=True)
    )

    totals = _collect_totals(conn, window, logins)
    data = _emit_data_json(
        window=window,
        identities=identities,
        bundles=bundles,
        percentiles=percentile_by_dim,
        totals=totals,
        conn=conn,
    )

    DATA_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATA_JSON_PATH.write_text(json.dumps(data, indent=2, default=_json_default))
    console.print(f"[green]Wrote {DATA_JSON_PATH}[/green]")

    conn.close()
    return data


def _run_revert_detection(conn, window: Window) -> None:
    try:
        from impact.fetch.revert_detector import detect_reverts
    except ImportError as e:
        console.print(f"[yellow]revert_detector not available yet: {e}[/yellow]")
        return
    n = detect_reverts(conn, window)
    console.print(f"  revert_detector: inserted {n} revert relationships")


def _compute_base_metrics(conn, window: Window, logins: list[str]) -> dict[str, MetricBundle]:
    """Compute leverage, blast, judgment, gravity (the four that don't depend on each other)."""
    from impact.metrics import blast, gravity, judgment, leverage

    bundles: dict[str, MetricBundle] = {}
    for name, module in [
        ("leverage", leverage),
        ("blast", blast),
        ("judgment", judgment),
        ("gravity", gravity),
    ]:
        console.print(f"  computing {name}…")
        bundles[name] = module.compute(conn, window, logins)
    return bundles


def _compute_review_capital(
    conn, window: Window, logins: list[str], blast_percentiles: dict[str, float]
) -> MetricBundle:
    from impact.metrics import review_capital

    console.print("  computing review_capital (stakes-weighted by blast percentile)…")
    return review_capital.compute(conn, window, logins, blast_percentiles)


def _collect_totals(conn, window: Window, logins: list[str]) -> dict[str, dict[str, int]]:
    """Per-engineer totals used for output_volume and card chrome."""
    rows = conn.execute(
        """
        SELECT pr.author_login AS login,
               COUNT(*) AS merged_prs,
               COALESCE(SUM(pr.additions + pr.deletions), 0) AS total_loc
        FROM pull_requests pr
        WHERE pr.merged_at >= ? AND pr.merged_at < ?
        GROUP BY pr.author_login
        """,
        (window.start.isoformat(), window.end.isoformat()),
    ).fetchall()
    by_author = {row["login"]: dict(row) for row in rows}

    review_rows = conn.execute(
        """
        SELECT r.reviewer_login AS login, COUNT(DISTINCT r.pr_number) AS reviews_given
        FROM reviews r
        JOIN pull_requests pr ON pr.number = r.pr_number
        WHERE pr.merged_at >= ? AND pr.merged_at < ?
        GROUP BY r.reviewer_login
        """,
        (window.start.isoformat(), window.end.isoformat()),
    ).fetchall()
    reviews_by_login = {row["login"]: row["reviews_given"] for row in review_rows}

    totals: dict[str, dict[str, int]] = {}
    for login in logins:
        pr_totals = by_author.get(login) or {}
        totals[login] = {
            "merged_prs": int(pr_totals.get("merged_prs", 0) or 0),
            "total_loc": int(pr_totals.get("total_loc", 0) or 0),
            "reviews_given": int(reviews_by_login.get(login, 0)),
        }
    return totals


def _output_volumes(totals: dict[str, dict[str, int]], logins: list[str]) -> dict[str, float]:
    """Log-scale then z-score: x-axis of the scatter plot."""
    raw = np.array(
        [
            math.log1p(max(0, totals[login]["merged_prs"]) * max(0, totals[login]["total_loc"]))
            for login in logins
        ]
    )
    std = raw.std() or 1.0
    z = (raw - raw.mean()) / std
    return dict(zip(logins, [float(v) for v in z], strict=True))


def _confidence_for_dim(
    dim: str, signals: dict, totals: dict
) -> tuple[Confidence, str, int]:
    """Returns (confidence, reason, sample_n) for a given dimension."""
    if dim == "leverage" or dim == "review_capital":
        n = int(signals.get("reviews_given", totals.get("reviews_given", 0)))
        conf = confidence_for_leverage(n) if dim == "leverage" else confidence_for_review_capital(n)
    elif dim == "blast":
        n = int(signals.get("merged_prs", totals.get("merged_prs", 0)))
        conf = confidence_for_blast(n)
    elif dim == "judgment":
        n = int(signals.get("merged_prs", totals.get("merged_prs", 0)))
        conf = confidence_for_judgment(n)
    elif dim == "gravity":
        n = int(signals.get("engagement_weeks", 0))
        conf = confidence_for_gravity(n)
    else:
        raise ValueError(f"unknown dimension: {dim}")
    return conf, reason_for_confidence(dim, conf, n), n


def _compose_composite_note(score_confidences: list[Confidence]) -> str | None:
    high = sum(1 for c in score_confidences if c == Confidence.HIGH)
    if high == 5:
        return None
    return f"based on {high} of 5 high-confidence dimensions"


def _emit_data_json(
    *,
    window: Window,
    identities: list,
    bundles: dict[str, MetricBundle],
    percentiles: dict[str, dict[str, float]],
    totals: dict[str, dict[str, int]],
    conn,
) -> dict:
    logins = [i.login for i in identities]
    output_z = _output_volumes(totals, logins)

    engineers_out: list[dict] = []
    thesis_definitions_used: dict[str, str] = {}

    signals_by_dim = {
        name: {r.login: r for r in bundles[name].results} for name in ALL_DIMENSIONS
    }

    for identity in identities:
        login = identity.login
        dim_percentiles = {d: percentiles[d][login] for d in ALL_DIMENSIONS}
        composite = composite_percentile([dim_percentiles[d] for d in ALL_DIMENSIONS])

        scores_block, per_dim_confidence = _build_scores_block(
            login, signals_by_dim, percentiles, totals[login]
        )

        quadrant = assign_quadrant(dim_percentiles["leverage"], output_z[login])
        peak = peak_dimension(dim_percentiles)
        thesis = thesis_phrase(quadrant, peak)
        thesis_definitions_used[thesis] = thesis_definition(quadrant, peak)

        engineers_out.append(
            {
                "login": login,
                "avatar_url": identity.avatar_url,
                "profile_url": identity.profile_url,
                "composite_percentile": round(composite, 2),
                "composite_confidence_note": _compose_composite_note(per_dim_confidence),
                "thesis": thesis,
                "scores": scores_block,
                "output_volume": round(output_z[login], 3),
                "totals": {
                    "merged_prs": totals[login]["merged_prs"],
                    "reviews_given": totals[login]["reviews_given"],
                    "total_loc": totals[login]["total_loc"],
                },
                "identification_source": identity.source,
                "quadrant": quadrant,
            }
        )

    engineers_out.sort(key=lambda e: e["composite_percentile"], reverse=True)
    top5 = [e["login"] for e in engineers_out[:5]]

    scatter = [
        {
            "login": e["login"],
            "x": e["output_volume"],
            "y": round(percentiles["leverage"][e["login"]], 2),
            "quadrant": e["quadrant"],
            "in_top5": e["login"] in top5,
        }
        for e in engineers_out
    ]

    dimensions_block = {
        dim: {
            "name": dim,
            "label": DIMENSION_LABELS[dim],
            "one_liner": DIMENSION_ONE_LINERS[dim],
            "formula_string": DIMENSION_FORMULA_STRINGS[dim],
            "formula_latex": "",
            "signal_descriptions": DIMENSION_SIGNAL_DESCRIPTIONS[dim],
        }
        for dim in ALL_DIMENSIONS
    }

    id_report = identification_report(conn, window)

    return {
        "meta": {
            "repo": REPO_FULL,
            "window_start": window.start.isoformat(),
            "window_end": window.end.isoformat(),
            "window_days": IMPACT_WINDOW_DAYS,
            "co_change_window_days": CO_CHANGE_WINDOW_DAYS,
            "generated_at": datetime.now(UTC).isoformat(),
            "engineer_count": len(engineers_out),
            "identification": {
                "org_member_count": id_report["org_member_count"],
                "heuristic_added_count": id_report["heuristic_added_count"],
                "bots_excluded": id_report["bots_excluded"],
            },
        },
        "engineers": engineers_out,
        "top5": top5,
        "scatter": scatter,
        "dimensions": dimensions_block,
        "methodology": {
            "summary": _methodology_summary(),
            "glossary": {
                "quadrants": QUADRANT_DEFINITIONS,
                "theses": thesis_definitions_used,
            },
            "whats_missing": WHATS_MISSING,
            "v2_signals": V2_SIGNALS,
        },
    }


def _build_scores_block(
    login: str,
    signals_by_dim: dict,
    percentiles: dict,
    totals: dict[str, int],
) -> tuple[dict, list[Confidence]]:
    block: dict = {}
    confidences: list[Confidence] = []
    for dim in ALL_DIMENSIONS:
        result = signals_by_dim[dim][login]
        signals = {k: float(v) for k, v in result.signals.items()}
        confidence, reason, _ = _confidence_for_dim(dim, result.signals, totals)
        block[dim] = {
            "raw_score": round(float(result.raw_score), 4),
            "percentile": round(percentiles[dim][login], 2),
            "confidence": confidence.value,
            "confidence_reason": reason,
            "signals": signals,
            "exemplars": [_exemplar_to_dict(e) for e in result.exemplars],
        }
        confidences.append(confidence)
    return block, confidences


def _exemplar_to_dict(exemplar) -> dict:
    return {
        "kind": exemplar.kind,
        "label": exemplar.label,
        "url": exemplar.url,
        "numbers": {k: float(v) for k, v in exemplar.numbers.items()},
    }


def _methodology_summary() -> str:
    return (
        "Engineers are ranked across five dimensions computed from public GitHub data: "
        "Leverage, Blast Radius, Judgment, Gravity, and Review Capital. Each dimension's "
        "raw score is percentile-ranked within the cohort; the composite is the mean of the five "
        "percentiles. Sample-size confidence is reported per dimension because percentiles alone "
        "don't expose how much data went into a number. Formulas are shown verbatim on every hover."
    )


def _json_default(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    raise TypeError(f"non-serializable: {type(obj).__name__}")
