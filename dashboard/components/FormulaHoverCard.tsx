"use client";

import type { DimensionMeta, DimensionScore } from "@/lib/types";

/**
 * Reusable hover content showing a dimension's formula with the engineer's numbers
 * substituted. Used by the per-dimension bar hover in EngineerCard and by the composite
 * percentile hover in the top-5 strip.
 *
 * Renders the plain-text formula string first, then a small table of signals with
 * the engineer's actual values, then the signal descriptions from the glossary.
 */
export function FormulaHoverCard({
  dimension,
  score,
}: {
  dimension: DimensionMeta;
  score: DimensionScore;
}) {
  const signalEntries = Object.entries(score.signals);

  return (
    <div className="space-y-3">
      <div>
        <div className="font-display text-base leading-tight text-zinc-100">
          {dimension.label}
        </div>
        <div className="text-xs text-zinc-500">{dimension.one_liner}</div>
      </div>

      <div className="rounded border border-zinc-800 bg-zinc-900/70 px-3 py-2 font-mono text-[11px] text-zinc-300">
        {dimension.formula_string}
      </div>

      {signalEntries.length > 0 ? (
        <div className="space-y-2">
          <div className="text-[10px] uppercase tracking-wider text-zinc-500">
            This engineer&apos;s values
          </div>
          <dl className="space-y-1 font-mono text-[11px]">
            {signalEntries.map(([key, value]) => (
              <div key={key} className="flex justify-between gap-3">
                <dt className="truncate text-zinc-400">{key}</dt>
                <dd className="text-zinc-100 tabular-nums">
                  {formatSignal(value)}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}

      <div className="border-t border-zinc-800 pt-2">
        <div className="text-[10px] uppercase tracking-wider text-zinc-500">
          Percentile · {score.percentile.toFixed(1)}
        </div>
        <div className="mt-0.5 text-[11px] text-zinc-400">
          {score.confidence_reason}
        </div>
      </div>
    </div>
  );
}

function formatSignal(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (Number.isInteger(value) && Math.abs(value) < 1e6) {
    return value.toLocaleString("en-US");
  }
  if (Math.abs(value) >= 1000) {
    return value.toLocaleString("en-US", {
      maximumFractionDigits: 0,
    });
  }
  return value.toFixed(3);
}

/** Composite-number hover content — explains the mean-of-5-percentiles math. */
export function CompositeHoverCard({
  composite,
  dimensionPercentiles,
  confidenceNote,
}: {
  composite: number;
  dimensionPercentiles: { label: string; percentile: number }[];
  confidenceNote: string | null;
}) {
  return (
    <div className="space-y-3">
      <div className="font-display text-base leading-tight text-zinc-100">
        Composite percentile
      </div>
      <div className="rounded border border-zinc-800 bg-zinc-900/70 px-3 py-2 font-mono text-[11px] text-zinc-300">
        composite = mean(5 dimension percentiles)
      </div>
      <dl className="space-y-1 font-mono text-[11px]">
        {dimensionPercentiles.map((d) => (
          <div key={d.label} className="flex justify-between gap-3">
            <dt className="text-zinc-400">{d.label}</dt>
            <dd className="text-zinc-100 tabular-nums">
              {d.percentile.toFixed(1)}
            </dd>
          </div>
        ))}
        <div className="flex justify-between gap-3 border-t border-zinc-800 pt-1">
          <dt className="text-zinc-300">mean</dt>
          <dd className="text-zinc-100 tabular-nums">{composite.toFixed(1)}</dd>
        </div>
      </dl>
      {confidenceNote ? (
        <div className="border-t border-zinc-800 pt-2 text-[11px] text-zinc-400">
          {confidenceNote}
        </div>
      ) : null}
    </div>
  );
}
