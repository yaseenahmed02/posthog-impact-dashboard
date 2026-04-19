"use client";

import * as React from "react";

import type { Quadrant } from "@/lib/types";

/**
 * Shape of the object recharts passes into `<Scatter shape={...}>`.
 * We only read the fields we need — the rest is ignored.
 */
export interface ScatterDotShapeProps {
  cx?: number;
  cy?: number;
  payload?: {
    login: string;
    x: number;
    y: number;
    quadrant: Quadrant;
    in_top5?: boolean;
  };
}

const ZINC_300 = "#d4d4d8";
const ZINC_100 = "#f4f4f5";
const ZINC_500 = "#71717a";
const ACCENT = "var(--accent)";

/**
 * Custom renderer for every scatter point.
 *
 *   - Top-5 engineers      → large (r=7), zinc-100 stroke, filled zinc-300
 *                             (or accent if they happen to sit in quiet_multiplier)
 *   - Quiet-multiplier dot → PostHog orange, r=5, opacity 0.8
 *   - Everything else      → zinc-500, r=4, opacity 0.35
 *
 * Each circle carries an aria-label so the chart is navigable with assistive tech.
 */
export function ScatterDot(props: ScatterDotShapeProps): React.ReactElement | null {
  const { cx, cy, payload } = props;

  if (cx == null || cy == null || payload == null) {
    return null;
  }

  const { login, quadrant, in_top5, x, y } = payload;
  const isQuietMultiplier = quadrant === "quiet_multiplier";

  if (in_top5) {
    return (
      <circle
        cx={cx}
        cy={cy}
        r={7}
        fill={isQuietMultiplier ? ACCENT : ZINC_300}
        stroke={ZINC_100}
        strokeWidth={2}
        role="img"
        aria-label={buildAriaLabel(login, x, y, quadrant)}
      />
    );
  }

  if (isQuietMultiplier) {
    return (
      <circle
        cx={cx}
        cy={cy}
        r={5}
        fill={ACCENT}
        opacity={0.8}
        role="img"
        aria-label={buildAriaLabel(login, x, y, quadrant)}
      />
    );
  }

  return (
    <circle
      cx={cx}
      cy={cy}
      r={4}
      fill={ZINC_500}
      opacity={0.35}
      role="img"
      aria-label={buildAriaLabel(login, x, y, quadrant)}
    />
  );
}

function buildAriaLabel(
  login: string,
  x: number,
  y: number,
  quadrant: Quadrant,
): string {
  return `${login}, output percentile ${x.toFixed(1)}, leverage percentile ${y.toFixed(
    1,
  )}, quadrant ${quadrant.replace("_", " ")}`;
}
