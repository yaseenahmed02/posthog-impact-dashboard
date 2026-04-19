"use client";

import Image from "next/image";
import * as React from "react";

import { InfoHoverIcon } from "@/components/InfoHoverIcon";
import {
  HoverCard,
  HoverCardContent,
  HoverCardTrigger,
} from "@/components/ui/hover-card";
import {
  DIMENSION_LABELS,
  DIMENSION_ORDER,
  type DimensionMeta,
  type DimensionName,
  type Engineer,
} from "@/lib/types";
import { cn, formatNumber, formatPercentile } from "@/lib/utils";

type DimensionLeader = {
  dimension: DimensionName;
  engineer: Engineer;
  percentile: number;
};

/**
 * Five-item strip showing the top engineer for each dimension. Rendered as a
 * single non-wrapping row (overflows horizontally on narrow viewports rather
 * than breaking onto multiple lines). Each leader's login is a hover card
 * trigger that reveals a summary with all five percentiles.
 */
export function LeadersStrip({
  engineers,
  dimensionsMeta,
}: {
  engineers: Engineer[];
  dimensionsMeta: Record<DimensionName, DimensionMeta>;
}) {
  const leaders = pickDimensionLeaders(engineers);

  if (leaders.length === 0) {
    return null;
  }

  return (
    <section
      aria-label="Dimension leaders"
      className={cn(
        "flex items-center gap-6 overflow-x-auto whitespace-nowrap",
        "rounded-lg border border-zinc-800 bg-zinc-900/40 px-5 py-3",
      )}
    >
      {leaders.map((leader) => (
        <LeaderItem
          key={leader.dimension}
          leader={leader}
          meta={dimensionsMeta[leader.dimension]}
        />
      ))}
    </section>
  );
}

function LeaderItem({
  leader,
  meta,
}: {
  leader: DimensionLeader;
  meta: DimensionMeta;
}) {
  return (
    <div className="flex flex-shrink-0 items-center gap-2">
      <span className="text-[11px] uppercase tracking-wider text-zinc-500">
        {DIMENSION_LABELS[leader.dimension]}
      </span>
      <LeaderLoginHover engineer={leader.engineer} />
      <span className="font-mono text-[13px] tabular-nums text-zinc-100">
        {formatPercentile(leader.percentile)}
      </span>
      <InfoHoverIcon ariaLabel={`${DIMENSION_LABELS[leader.dimension]} definition`}>
        <div className="space-y-1">
          <div className="font-display text-sm text-zinc-100">{meta.label}</div>
          <p className="text-[12px] leading-relaxed text-zinc-400">
            {meta.one_liner}
          </p>
        </div>
      </InfoHoverIcon>
    </div>
  );
}

function LeaderLoginHover({ engineer }: { engineer: Engineer }) {
  return (
    <HoverCard openDelay={120} closeDelay={80}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          className={cn(
            "font-mono text-[12px] tabular-nums text-zinc-300",
            "underline decoration-dotted decoration-zinc-700 underline-offset-4",
            "transition-colors hover:text-zinc-100 hover:decoration-zinc-400",
            "focus:outline-none focus-visible:text-zinc-100",
          )}
        >
          @{engineer.login}
        </button>
      </HoverCardTrigger>
      <HoverCardContent side="bottom" align="center" className="w-72">
        <EngineerSummary engineer={engineer} />
      </HoverCardContent>
    </HoverCard>
  );
}

function EngineerSummary({ engineer }: { engineer: Engineer }) {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <Image
          src={engineer.avatar_url}
          alt={`${engineer.login} avatar`}
          width={32}
          height={32}
          unoptimized
          className="rounded-full border border-zinc-800 bg-zinc-900"
        />
        <div className="flex flex-col">
          <span className="font-mono text-[12px] tabular-nums text-zinc-200">
            @{engineer.login}
          </span>
          <span className="text-[11px] text-zinc-500">{engineer.thesis}</span>
        </div>
      </div>

      <div className="rounded border border-zinc-800 bg-zinc-900/70 px-3 py-2">
        <div className="flex items-baseline justify-between">
          <span className="text-[10px] uppercase tracking-wider text-zinc-500">
            Composite
          </span>
          <span className="font-mono text-xl tabular-nums text-zinc-100">
            {formatPercentile(engineer.composite_percentile)}
          </span>
        </div>
      </div>

      <dl className="space-y-1 font-mono text-[11px]">
        {DIMENSION_ORDER.map((name) => (
          <div key={name} className="flex justify-between gap-3">
            <dt className="text-zinc-400">{DIMENSION_LABELS[name]}</dt>
            <dd className="text-zinc-100 tabular-nums">
              {formatPercentile(engineer.scores[name].percentile)}
            </dd>
          </div>
        ))}
      </dl>

      <div className="border-t border-zinc-800 pt-2 font-mono text-[11px] tabular-nums text-zinc-500">
        {formatNumber(engineer.totals.merged_prs)} PRs ·{" "}
        {formatNumber(engineer.totals.reviews_given)} reviews
      </div>
    </div>
  );
}

/**
 * For each dimension, select the engineer with the highest percentile on that
 * dimension. Ties broken by composite percentile, then by login for stability.
 */
function pickDimensionLeaders(engineers: Engineer[]): DimensionLeader[] {
  if (engineers.length === 0) return [];

  const leaders: DimensionLeader[] = [];
  for (const dimension of DIMENSION_ORDER) {
    let best: Engineer | null = null;
    for (const engineer of engineers) {
      if (best === null || beatsOn(engineer, best, dimension)) {
        best = engineer;
      }
    }
    if (best !== null) {
      leaders.push({
        dimension,
        engineer: best,
        percentile: best.scores[dimension].percentile,
      });
    }
  }
  return leaders;
}

function beatsOn(
  candidate: Engineer,
  incumbent: Engineer,
  dimension: DimensionName,
): boolean {
  const candScore = candidate.scores[dimension].percentile;
  const incScore = incumbent.scores[dimension].percentile;
  if (candScore !== incScore) return candScore > incScore;
  if (candidate.composite_percentile !== incumbent.composite_percentile) {
    return candidate.composite_percentile > incumbent.composite_percentile;
  }
  return candidate.login < incumbent.login;
}
