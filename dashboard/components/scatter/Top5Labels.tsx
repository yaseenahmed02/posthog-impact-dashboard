"use client";

import * as React from "react";
import { useXAxisScale, useYAxisScale } from "recharts";

import type { ScatterPoint } from "@/lib/types";

const LABEL_OFFSET_X = 12;
const LABEL_OFFSET_Y = -6;
const LABEL_LINE_HEIGHT_PX = 15;
const COLLISION_TOLERANCE_PX = 14;
/** Fraction of cohort percentile range above which we flip labels to the LEFT of the dot. */
const RIGHT_EDGE_THRESHOLD = 80;

type LabelSide = "left" | "right";

type PositionedLabel = {
  login: string;
  cx: number;
  cy: number;
  labelX: number;
  labelY: number;
  side: LabelSide;
  approxWidth: number;
};

/**
 * Renders a small `@login` label next to each top-5 point with a thin leader
 * line connecting the dot to the label. Labels that would collide in screen
 * space are staggered vertically so every name is readable.
 *
 * Rendered as SVG inside the plot area so labels track axis scales on resize.
 */
export function Top5Labels({
  points,
}: {
  points: ScatterPoint[];
}): React.ReactElement | null {
  const xScale = useXAxisScale();
  const yScale = useYAxisScale();

  if (!xScale || !yScale) return null;

  const positioned = positionLabels(points, xScale, yScale);
  if (positioned.length === 0) return null;

  return (
    <g className="pointer-events-none" aria-hidden="true">
      {positioned.map((p) => {
        const lineEndX = p.side === "right" ? p.labelX - 3 : p.labelX + 3;
        return (
          <g key={p.login}>
            <line
              x1={p.cx}
              y1={p.cy}
              x2={lineEndX}
              y2={p.labelY - 4}
              stroke="#52525b"
              strokeWidth={0.75}
            />
            <text
              x={p.labelX}
              y={p.labelY}
              fontFamily="var(--font-mono)"
              fontSize={12}
              fontWeight={500}
              textAnchor={p.side === "left" ? "end" : "start"}
              fill="#e4e4e7"
              style={{ paintOrder: "stroke" }}
              stroke="#09090b"
              strokeWidth={3}
              strokeLinejoin="round"
            >
              @{p.login}
            </text>
          </g>
        );
      })}
    </g>
  );
}

type ScaleFn = (v: number) => number | undefined;

/** Compute a non-colliding screen-space position for each top-5 label.
 *
 * Labels for dots near the right edge (x percentile ≥ RIGHT_EDGE_THRESHOLD) are
 * flipped to the LEFT of the dot so they don't extend past the plot area. Labels
 * are then staggered vertically within each side to avoid overlap.
 */
function positionLabels(
  points: ScatterPoint[],
  xScale: ScaleFn,
  yScale: ScaleFn,
): PositionedLabel[] {
  const candidates: PositionedLabel[] = [];
  for (const point of points) {
    if (!point.in_top5) continue;
    const cx = xScale(point.x);
    const cy = yScale(point.y);
    if (cx == null || cy == null) continue;

    const side: LabelSide = point.x >= RIGHT_EDGE_THRESHOLD ? "left" : "right";
    const approxWidth = (point.login.length + 1) * 7;
    candidates.push({
      login: point.login,
      cx,
      cy,
      labelX: side === "right" ? cx + LABEL_OFFSET_X : cx - LABEL_OFFSET_X,
      labelY: cy + LABEL_OFFSET_Y,
      side,
      approxWidth,
    });
  }

  // Collision resolution per side independently so left/right labels don't
  // interact across the dot-cluster.
  for (const side of ["left", "right"] as const) {
    const group = candidates.filter((c) => c.side === side);
    group.sort((a, b) => a.labelY - b.labelY);
    for (let i = 1; i < group.length; i += 1) {
      const prev = group[i - 1];
      const self = group[i];
      if (self.labelY - prev.labelY < COLLISION_TOLERANCE_PX) {
        self.labelY = prev.labelY + LABEL_LINE_HEIGHT_PX;
      }
    }
  }

  return candidates;
}
