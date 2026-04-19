"use client";

import * as React from "react";

/**
 * Legend strip that sits under the scatter plot. Explains the three dot styles
 * so readers don't have to decode them from the plot alone.
 */
export function ScatterLegend(): React.ReactElement {
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-[11px] text-zinc-400">
      <LegendItem>
        <Swatch
          kind="top5"
          ariaLabel="Large filled circle with zinc stroke"
        />
        <span>
          Top 5 composite — labeled with{" "}
          <span className="font-mono text-zinc-300">@login</span>
        </span>
      </LegendItem>

      <LegendItem>
        <Swatch kind="quiet" ariaLabel="PostHog-orange dot" />
        <span>
          <span className="text-zinc-200">Quiet multipliers</span> — high
          leverage, modest output
        </span>
      </LegendItem>

      <LegendItem>
        <Swatch kind="other" ariaLabel="Muted zinc dot" />
        <span>Other ranked engineers</span>
      </LegendItem>
    </div>
  );
}

function LegendItem({ children }: { children: React.ReactNode }) {
  return <span className="inline-flex items-center gap-2">{children}</span>;
}

function Swatch({
  kind,
  ariaLabel,
}: {
  kind: "top5" | "quiet" | "other";
  ariaLabel: string;
}) {
  if (kind === "top5") {
    return (
      <svg width={18} height={18} aria-label={ariaLabel} role="img">
        <circle
          cx={9}
          cy={9}
          r={6}
          fill="#d4d4d8"
          stroke="#f4f4f5"
          strokeWidth={2}
        />
      </svg>
    );
  }
  if (kind === "quiet") {
    return (
      <svg width={14} height={14} aria-label={ariaLabel} role="img">
        <circle cx={7} cy={7} r={5} fill="var(--accent)" opacity={0.8} />
      </svg>
    );
  }
  return (
    <svg width={14} height={14} aria-label={ariaLabel} role="img">
      <circle cx={7} cy={7} r={4} fill="#71717a" opacity={0.35} />
    </svg>
  );
}
