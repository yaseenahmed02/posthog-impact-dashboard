"use client";

import * as React from "react";
import {
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { Engineer, Quadrant, ScatterPoint } from "@/lib/types";

import {
  LEVERAGE_MIDLINE,
  OUTPUT_MIDLINE,
  X_AXIS_DOMAIN,
  Y_AXIS_DOMAIN,
} from "./scatter/constants";
import { PlotAreaReporter, type PlotAreaRect } from "./scatter/PlotAreaReporter";
import { QuadrantLabels } from "./scatter/QuadrantLabels";
import { ScatterDot, type ScatterDotShapeProps } from "./scatter/ScatterDot";
import { ScatterLegend } from "./scatter/ScatterLegend";
import { ScatterTooltip } from "./scatter/ScatterTooltip";
import { Top5Labels } from "./scatter/Top5Labels";

// Recharts passes the full ScatterShapeProps into shape callbacks. We only read
// cx/cy/payload, so we loosen the callback parameter here and let ScatterDot's
// strict typing handle the actual rendering.
function renderScatterDot(props: unknown) {
  return <ScatterDot {...(props as ScatterDotShapeProps)} />;
}

const CHART_MARGIN = { top: 32, right: 36, bottom: 32, left: 32 };
const AXIS_TICK_STYLE = {
  fontFamily: "var(--font-mono)",
  fontSize: 11,
  fill: "#71717a",
};

export interface ImpactScatterProps {
  points: ScatterPoint[];
  engineersByLogin: Record<string, Engineer>;
  quadrantGlossary: Record<Quadrant, string>;
  top5Logins: string[];
}

/**
 * Leverage (Y) vs Output-Volume-z-score (X) quadrant chart.
 * The "quiet multipliers" quadrant (top-left) dots render in PostHog orange;
 * every other non-top-5 dot is zinc. Top-5 engineers are labeled with @login.
 * Each of the four quadrant labels has a hover-card defining the quadrant.
 */
export function ImpactScatter({
  points,
  engineersByLogin,
  quadrantGlossary,
  top5Logins,
}: ImpactScatterProps): React.ReactElement {
  const [plotArea, setPlotArea] = React.useState<PlotAreaRect | null>(null);

  if (points.length === 0) {
    return <EmptyState />;
  }

  // Transform x from log-z-score to percentile rank. The underlying pipeline value is
  // informative but visually compresses the top-5 into a tight top-right cluster (the
  // output distribution is left-tailed — many engineers have few merged PRs). Ranking
  // to percentile spreads points evenly and makes the quadrant split at x=50 meaningful.
  const rankedPoints = toPercentileX(points);
  const data = mergeTop5Flag(rankedPoints, top5Logins, engineersByLogin);

  return (
    <section
      aria-label="Leverage versus output-volume scatter plot, axes as cohort percentiles"
      className="flex flex-col gap-4"
    >
      <div className="relative h-[420px] w-full sm:h-[560px]">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={CHART_MARGIN}>
            <CartesianGrid
              stroke="#27272a"
              strokeDasharray="2 4"
              vertical
              horizontal
            />

            <XAxis
              type="number"
              dataKey="x"
              name="output percentile"
              domain={X_AXIS_DOMAIN}
              ticks={[0, 25, 50, 75, 100]}
              tick={AXIS_TICK_STYLE}
              tickLine={false}
              axisLine={{ stroke: "#3f3f46" }}
              label={{
                value: "output percentile  (merged PRs × LOC)",
                position: "insideBottom",
                offset: -12,
                style: {
                  ...AXIS_TICK_STYLE,
                  fill: "#a1a1aa",
                  textAnchor: "middle",
                },
              }}
            />

            <YAxis
              type="number"
              dataKey="y"
              name="leverage percentile"
              domain={Y_AXIS_DOMAIN}
              ticks={[0, 25, 50, 75, 100]}
              tick={AXIS_TICK_STYLE}
              tickLine={false}
              axisLine={{ stroke: "#3f3f46" }}
              label={{
                value: "leverage percentile",
                angle: -90,
                position: "insideLeft",
                offset: 16,
                style: {
                  ...AXIS_TICK_STYLE,
                  fill: "#a1a1aa",
                  textAnchor: "middle",
                },
              }}
            />

            <ReferenceLine
              x={OUTPUT_MIDLINE}
              stroke="#27272a"
              strokeWidth={1}
              strokeDasharray="4 4"
              ifOverflow="extendDomain"
            />
            <ReferenceLine
              y={LEVERAGE_MIDLINE}
              stroke="#27272a"
              strokeWidth={1}
              strokeDasharray="4 4"
              ifOverflow="extendDomain"
            />

            <Tooltip
              cursor={{ stroke: "#3f3f46", strokeDasharray: "3 3" }}
              content={<ScatterTooltip />}
            />

            <Scatter
              name="engineers"
              data={data}
              shape={renderScatterDot}
              isAnimationActive={false}
            />

            <Top5Labels points={data} />
            <PlotAreaReporter onChange={setPlotArea} />
          </ScatterChart>
        </ResponsiveContainer>

        <QuadrantLabels plotArea={plotArea} glossary={quadrantGlossary} />
      </div>

      <ScatterLegend />
    </section>
  );
}

/**
 * Replace each point's `x` with its percentile rank (1..100) across the cohort's
 * x values. Ties share the midpoint of their joint rank (average method). The
 * result spreads points evenly on a bounded, readable axis — no more left-tail
 * compression that crammed the top-5 into a tiny top-right corner.
 */
function toPercentileX(points: ScatterPoint[]): ScatterPoint[] {
  const n = points.length;
  if (n === 0) return points;

  const indexed = points.map((p, i) => ({ i, x: p.x }));
  indexed.sort((a, b) => a.x - b.x);

  const rankByIndex = new Map<number, number>();
  let cursor = 0;
  while (cursor < n) {
    let end = cursor;
    while (end + 1 < n && indexed[end + 1].x === indexed[cursor].x) end += 1;
    const averageRank = (cursor + end) / 2 + 1;
    for (let k = cursor; k <= end; k += 1) {
      rankByIndex.set(indexed[k].i, averageRank);
    }
    cursor = end + 1;
  }

  return points.map((p, i) => ({ ...p, x: (rankByIndex.get(i)! / n) * 100 }));
}

/**
 * Ensures every point carries an authoritative `in_top5` flag, preferring the
 * explicit `top5Logins` input so the chart stays correct even if the data
 * generator drifts. Also drops points referring to unknown engineers.
 */
function mergeTop5Flag(
  points: ScatterPoint[],
  top5Logins: string[],
  engineersByLogin: Record<string, Engineer>,
): ScatterPoint[] {
  const top5Set = new Set(top5Logins);
  return points
    .filter((p) => engineersByLogin[p.login] != null)
    .map((p) => ({ ...p, in_top5: top5Set.has(p.login) }));
}

function EmptyState() {
  return (
    <div className="flex h-[420px] w-full items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900/30 text-sm text-zinc-500 sm:h-[560px]">
      No scatter data available for the current window.
    </div>
  );
}
