# PostHog Engineer Impact Dashboard

**Live:** https://dashboard-rho-six-91.vercel.app
**Walkthrough:** [link coming]
**Repo:** https://github.com/yaseenahmed02/posthog-impact-dashboard

A five-dimensional impact ranking for engineers on `PostHog/posthog` over the last 90 days, built as a take-home for Workweave.

---

## Thesis

Volume is dead in 2026. An engineer who merges 200 PRs in 90 days isn't necessarily the most impactful engineer on the team — AI coding agents can now generate volume at a rate no human can match. What *matters*, and what this dashboard measures, is the part of engineering work that AI can't do well yet:

- **Leverage** — does your work multiply others' work? Reviews given on non-trivial PRs, reviews that caused revisions, downstream merges onto your code, citations to your PRs.
- **Blast Radius** — what's the footprint of what you ship? Centrality-weighted LOC (files that lots of PRs touch count more), modal-author subsystems, T-shape directory breadth, cross-consumer reach, clean landings of large refactors.
- **Judgment** — does your work stay shipped? Revert rate, first-time-approval rate, absence of hotfix chains on your recent files.
- **Gravity** — are you consistently present or a drive-by? Weekly continuity, return-to-area cadence, picking up issues authored by others, engagement weeks.
- **Review Capital** — does the org implicitly trust you with high-stakes review? PageRank on the directed reviewer→author graph (senior reviewers keep pulling you into their PRs), weighted by each author's blast percentile.

Each engineer's raw score on each dimension is percentile-ranked against the cohort. The composite is the unweighted mean of the five percentiles. Every score on every card on the main page is hoverable to reveal the exact formula with the engineer's numbers substituted in — the methodology is never hidden.

The scatter plot carries the sharpest thesis: quiet multipliers live in the top-left — high leverage, modest shipped volume. Those are the engineers AI-volume metrics miss. They're rendered in PostHog orange, the only use of accent color on the page.

---

## Run it locally

### Pipeline (Python, produces `data.json`)

```bash
cd pipeline
uv sync --extra dev
export GITHUB_TOKEN=ghp_...   # or run `gh auth login` and we'll source it
SKIP_COMMITS=1 uv run impact fetch     # ~3-5 min (bucket-paginated GitHub GraphQL)
uv run impact compute                  # ~30s, all 5 metrics
uv run impact validate                 # schema + sanity checks + top-5 terminal render
cp out/data.json ../dashboard/public/data.json
```

Cache lives at `pipeline/cache/github.db` (SQLite). Re-running skips already-fetched queries.

### Dashboard (Next.js static export)

```bash
cd dashboard
npm install
npm run build           # produces out/ ready for static hosting
npx serve out           # preview locally
```

Or open the live link above.

---

## Methodology highlights

- **Cohort (118 engineers):** union of `/orgs/PostHog/members` (27 public) and anyone with ≥5 merged PRs in the window. Bots filtered by regex + explicit exclusion (e.g. `mendral-app`, an Organization-type account with 217 automated chore PRs, excluded). Full identification breakdown on `/methodology`.
- **Percentile-based composite:** each dimension's raw score is ranked within the cohort. The composite is `mean(5 percentiles)`. No weighted sum of units-that-don't-compose.
- **Sample-size confidence:** every dimension score carries a `high` / `limited` / `insufficient` tier (visible as a colored dot next to each bar). A 2-PR engineer's Judgment doesn't get the same treatment as a 50-PR engineer's.
- **Review Capital as graph:** the standout signal. Directed reviewer→author edges, weighted by review count, PageRank at damping 0.85. Designed to capture trust that can't be farmed by volume — it's conferred by whose PRs you get pulled into.

---

## Honest limitations

This is a 90-day snapshot of one repo with what public GitHub exposes. The biggest things this analysis **cannot** see — and a roadmap for a real version of this product — are surfaced on the `/methodology` page. Highlights:

- **No Slack / async discussion** where architecture gets decided and mentorship actually happens.
- **No incident / on-call data** — who gets paged, who writes postmortems.
- **No design docs / RFCs** — a senior engineer's real output is often a doc, not a PR.
- **No peer feedback from 1:1s** — the ground truth of "this person unblocked me."
- **No internal tools** — PostHog dogfoods its own product; those contributions don't land in `posthog/posthog`.

Two signals were explicitly deferred to v2 for time budget and are noted in the methodology:

- **Git-blame line survival (30 days)** — would require a full repo clone + blame pass.
- **Co-change PageRank centrality (180 days)** — the original Blast Radius centrality term. Fetching per-commit file diffs for 180 days costs ~30 min of REST round-trips; we substituted a cheaper proxy (90-day file-touch frequency) that correlates well but is strictly weaker.

The 12-month history heuristic for engineer identification was also dropped — we don't fetch pre-window PRs, so the filter had no data to check against. The per-metric confidence tiers already surface sprint contributors with appropriate dimness.

---

## Time

Build time: [to be filled in after stopping timer]

---

## Architecture

```
pipeline/ (Python 3.11 + uv)              dashboard/ (Next.js 16 + React 19 + Tailwind v4)
├── src/impact/
│   ├── fetch/       GitHub GraphQL + REST, SQLite response cache
│   ├── cache/       SQLite schema + connection + upserts
│   ├── engineers/   cohort identification + bot filter
│   ├── graph/       review graph + (co-change) PageRank
│   ├── metrics/     leverage, blast, judgment, gravity, review_capital
│   └── transform/   assemble → data.json, audit reports, validate
├── schemas/         data_schema.json (JSON Schema, locked Phase 0)
├── tests/           116 tests, pytest
└── out/data.json    pre-computed, committed to dashboard/public/

dashboard/
├── app/
│   ├── page.tsx             server component, imports data.json at build time
│   └── methodology/         dedicated route for the full writeup
├── components/
│   ├── TopFive / EngineerCard / DimensionBars / LeadersStrip
│   ├── ImpactScatter + scatter/ (quadrant labels, custom dots, tooltip, legend)
│   ├── DetailPanel          slide-in sheet, per-engineer breakdown
│   ├── FormulaHoverCard     reusable formula substitution
│   ├── ConfidenceDot        green / amber / gray per-dimension sample tier
│   ├── InfoHoverIcon        the visible "this is hoverable" cue
│   └── MethodologyLink      always-visible route to /methodology
├── lib/
│   ├── types.ts             source-of-truth mirroring pipeline's JSON schema
│   └── utils.ts             cn, formatters
└── public/data.json         pre-computed by pipeline, imported at build
```

Every number on the main page traces to a field in `data.json`. No hardcoded values. Every formula is rendered verbatim from the methodology glossary emitted by the pipeline.
