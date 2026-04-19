"use client";

import * as React from "react";

import { ConfidenceDot } from "@/components/ConfidenceDot";
import { FormulaHoverCard } from "@/components/FormulaHoverCard";
import { InfoHoverIcon } from "@/components/InfoHoverIcon";
import {
  DIMENSION_LABELS,
  DIMENSION_ORDER,
  type DimensionMeta,
  type DimensionName,
  type DimensionScore,
  type Engineer,
} from "@/lib/types";
import { cn, formatPercentile } from "@/lib/utils";

/**
 * Five horizontal percentile bars for one engineer, in canonical dimension order:
 * Leverage → Blast → Judgment → Gravity → Review Capital.
 *
 * Each row has: label · confidence dot · bar · percentile · info icon (formula hover).
 */
export function DimensionBars({
  engineer,
  dimensionsMeta,
}: {
  engineer: Engineer;
  dimensionsMeta: Record<DimensionName, DimensionMeta>;
}) {
  return (
    <ul className="flex flex-col gap-2.5" aria-label="Dimension percentiles">
      {DIMENSION_ORDER.map((dimension) => (
        <DimensionBarRow
          key={dimension}
          dimension={dimension}
          score={engineer.scores[dimension]}
          meta={dimensionsMeta[dimension]}
        />
      ))}
    </ul>
  );
}

function DimensionBarRow({
  dimension,
  score,
  meta,
}: {
  dimension: DimensionName;
  score: DimensionScore;
  meta: DimensionMeta;
}) {
  const percentileLabel = formatPercentile(score.percentile);
  const fillWidth = `${Math.max(0, Math.min(100, score.percentile))}%`;

  return (
    <li
      className="grid grid-cols-[88px_10px_1fr_auto] items-center gap-2.5"
      onClick={stopRowPropagation}
    >
      <span className="truncate text-[11px] uppercase tracking-wider text-zinc-400">
        {DIMENSION_LABELS[dimension]}
      </span>

      <ConfidenceDot
        confidence={score.confidence}
        reason={score.confidence_reason}
      />

      <BarTrack percentile={score.percentile} widthStyle={fillWidth} />

      <span className="flex items-center gap-1.5 justify-self-end">
        <span
          aria-label={`${DIMENSION_LABELS[dimension]} percentile ${percentileLabel}`}
          className="min-w-[2ch] text-right font-mono text-[12px] tabular-nums text-zinc-100"
        >
          {percentileLabel}
        </span>
        <InfoHoverIcon ariaLabel={`${DIMENSION_LABELS[dimension]} formula`}>
          <FormulaHoverCard dimension={meta} score={score} />
        </InfoHoverIcon>
      </span>
    </li>
  );
}

function stopRowPropagation(event: React.MouseEvent<HTMLLIElement>) {
  // Per-bar hover affordances (info icon, confidence dot) must not bubble to
  // the parent EngineerCard's onClick — otherwise hovering to read a formula
  // would open the detail panel.
  event.stopPropagation();
}

function BarTrack({
  percentile,
  widthStyle,
}: {
  percentile: number;
  widthStyle: string;
}) {
  return (
    <div
      role="progressbar"
      aria-valuenow={Math.round(percentile)}
      aria-valuemin={0}
      aria-valuemax={100}
      className={cn(
        "h-1.5 w-full overflow-hidden rounded-full bg-zinc-800",
      )}
    >
      <div
        className="h-full rounded-full bg-zinc-200"
        style={{ width: widthStyle }}
      />
    </div>
  );
}
