"use client";

import * as React from "react";

import type { Quadrant } from "@/lib/types";
import { QUADRANT_LABELS } from "@/lib/types";

/** Shape of the payload recharts passes into a custom <Tooltip content={...}>. */
export interface ScatterTooltipItem {
  payload?: {
    login?: string;
    x?: number;
    y?: number;
    quadrant?: Quadrant;
  };
}

export interface ScatterTooltipProps {
  active?: boolean;
  payload?: ScatterTooltipItem[];
}

/**
 * Custom tooltip rendered for every scatter point.
 * Styled to match the zinc-900 card look used elsewhere in the dashboard.
 */
export function ScatterTooltip({
  active,
  payload,
}: ScatterTooltipProps): React.ReactElement | null {
  if (!active || !payload?.length) {
    return null;
  }

  const data = payload[0]?.payload;
  if (!data?.login) {
    return null;
  }

  const { login, x, y, quadrant } = data;
  const quadrantLabel = quadrant ? QUADRANT_LABELS[quadrant] : "—";

  return (
    <div
      role="tooltip"
      className="rounded-md border border-zinc-800 bg-zinc-950/95 px-3 py-2 shadow-xl shadow-black/40 backdrop-blur"
    >
      <div className="font-mono text-xs text-zinc-100">@{login}</div>
      <dl className="mt-1.5 space-y-0.5 font-mono text-[11px] tabular-nums text-zinc-400">
        <Row label="output pct" value={formatPercentile(x)} />
        <Row label="leverage pct" value={formatPercentile(y)} />
        <Row label="quadrant" value={quadrantLabel} />
      </dl>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-zinc-500">{label}</dt>
      <dd className="text-zinc-200">{value}</dd>
    </div>
  );
}

function formatPercentile(n: number | undefined): string {
  if (n == null || !Number.isFinite(n)) return "—";
  return n.toFixed(1);
}
