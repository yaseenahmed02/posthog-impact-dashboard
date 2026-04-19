"use client";

import Image from "next/image";
import * as React from "react";

import { DimensionBars } from "@/components/DimensionBars";
import { CompositeHoverCard } from "@/components/FormulaHoverCard";
import { InfoHoverIcon } from "@/components/InfoHoverIcon";
import { Card, CardContent } from "@/components/ui/card";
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
import { cn, formatLoc, formatNumber, formatPercentile } from "@/lib/utils";

/**
 * Single top-5 engineer card: avatar, rank, login, composite percentile, thesis,
 * five dimension bars, totals footer. Whole card opens a detail panel on click.
 *
 * The rank "1" is rendered larger in Fraunces to visually distinguish the leader;
 * no color change unless the engineer is in the `quiet_multiplier` quadrant, in
 * which case PostHog-orange accent is applied to the rank badge only.
 */
export function EngineerCard({
  engineer,
  rank,
  dimensionsMeta,
  thesisGlossary,
  onOpenDetail,
}: {
  engineer: Engineer;
  rank: number;
  dimensionsMeta: Record<DimensionName, DimensionMeta>;
  thesisGlossary: Record<string, string>;
  onOpenDetail: (login: string) => void;
}) {
  const handleActivate = React.useCallback(() => {
    onOpenDetail(engineer.login);
  }, [engineer.login, onOpenDetail]);

  const handleKeyDown = React.useCallback(
    (event: React.KeyboardEvent<HTMLDivElement>) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        handleActivate();
      }
    },
    [handleActivate],
  );

  const isQuietMultiplier = engineer.quadrant === "quiet_multiplier";
  const isLeader = rank === 1;

  return (
    <Card
      role="button"
      tabIndex={0}
      aria-label={`Open detail for ${engineer.login}`}
      onClick={handleActivate}
      onKeyDown={handleKeyDown}
      className={cn(
        "group relative flex cursor-pointer flex-col",
        "hover:border-zinc-700 focus-visible:border-zinc-600",
        isLeader && "ring-1 ring-zinc-800",
      )}
    >
      <CardContent className="flex flex-col gap-4 p-5 pt-5">
        <CardHeaderRow
          engineer={engineer}
          rank={rank}
          isLeader={isLeader}
          isQuietMultiplier={isQuietMultiplier}
        />
        <CompositeBlock
          engineer={engineer}
          isLeader={isLeader}
          thesisGlossary={thesisGlossary}
        />
        <DimensionBars engineer={engineer} dimensionsMeta={dimensionsMeta} />
        <TotalsFooter engineer={engineer} />
      </CardContent>
    </Card>
  );
}

function CardHeaderRow({
  engineer,
  rank,
  isLeader,
  isQuietMultiplier,
}: {
  engineer: Engineer;
  rank: number;
  isLeader: boolean;
  isQuietMultiplier: boolean;
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="flex items-center gap-3">
        <Image
          src={engineer.avatar_url}
          alt={`${engineer.login} avatar`}
          width={40}
          height={40}
          unoptimized
          className="rounded-full border border-zinc-800 bg-zinc-900"
        />
        <div className="flex flex-col">
          <span className="font-mono text-[12px] tabular-nums text-zinc-400">
            @{engineer.login}
          </span>
          <span className="text-[10px] uppercase tracking-wider text-zinc-600">
            {engineer.identification_source === "org_member"
              ? "Org member"
              : "Active contributor"}
          </span>
        </div>
      </div>
      <RankBadge
        rank={rank}
        isLeader={isLeader}
        isQuietMultiplier={isQuietMultiplier}
      />
    </div>
  );
}

function RankBadge({
  rank,
  isLeader,
  isQuietMultiplier,
}: {
  rank: number;
  isLeader: boolean;
  isQuietMultiplier: boolean;
}) {
  return (
    <span
      aria-label={`Rank ${rank}`}
      className={cn(
        "font-display leading-none tabular-nums",
        isLeader ? "text-4xl" : "text-2xl",
        isQuietMultiplier ? "text-accent" : "text-zinc-500",
      )}
    >
      #{rank}
    </span>
  );
}

function CompositeBlock({
  engineer,
  isLeader,
  thesisGlossary,
}: {
  engineer: Engineer;
  isLeader: boolean;
  thesisGlossary: Record<string, string>;
}) {
  const percentileLabel = formatPercentile(engineer.composite_percentile);
  const dimensionPercentiles = DIMENSION_ORDER.map((name) => ({
    label: DIMENSION_LABELS[name],
    percentile: engineer.scores[name].percentile,
  }));

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-end gap-2">
        <span
          className={cn(
            "font-mono tabular-nums leading-none text-zinc-100",
            isLeader ? "text-6xl" : "text-5xl",
          )}
        >
          {percentileLabel}
        </span>
        <span className="pb-1 text-[11px] uppercase tracking-wider text-zinc-500">
          composite
        </span>
        <span onClick={stopPropagation} className="inline-flex">
          <InfoHoverIcon
            ariaLabel="Composite percentile formula"
            className="mb-1.5"
          >
            <CompositeHoverCard
              composite={engineer.composite_percentile}
              dimensionPercentiles={dimensionPercentiles}
              confidenceNote={engineer.composite_confidence_note}
            />
          </InfoHoverIcon>
        </span>
      </div>
      <ThesisLine thesis={engineer.thesis} thesisGlossary={thesisGlossary} />
    </div>
  );
}

function stopPropagation(event: React.MouseEvent<HTMLElement>) {
  event.stopPropagation();
}

function ThesisLine({
  thesis,
  thesisGlossary,
}: {
  thesis: string;
  thesisGlossary: Record<string, string>;
}) {
  const definition = thesisGlossary[thesis];
  if (!definition) {
    return (
      <p className="text-[13px] leading-snug text-zinc-300">{thesis}</p>
    );
  }

  return (
    <HoverCard openDelay={120} closeDelay={80}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          onClick={(event) => event.stopPropagation()}
          className={cn(
            "text-left text-[13px] leading-snug text-zinc-300",
            "underline decoration-dotted decoration-zinc-600 underline-offset-4",
            "transition-colors hover:decoration-zinc-400 focus:outline-none",
            "focus-visible:decoration-zinc-300",
          )}
        >
          {thesis}
        </button>
      </HoverCardTrigger>
      <HoverCardContent side="bottom" align="start" className="w-80">
        <div className="space-y-2">
          <div className="font-display text-sm text-zinc-100">{thesis}</div>
          <p className="text-[12px] leading-relaxed text-zinc-400">
            {definition}
          </p>
        </div>
      </HoverCardContent>
    </HoverCard>
  );
}

function TotalsFooter({ engineer }: { engineer: Engineer }) {
  const { merged_prs, reviews_given, total_loc } = engineer.totals;
  return (
    <div className="flex items-center gap-1.5 border-t border-zinc-800 pt-3 font-mono text-[11px] tabular-nums text-zinc-500">
      <span>{formatNumber(merged_prs)} PRs</span>
      <Dot />
      <span>{formatNumber(reviews_given)} reviews</span>
      <Dot />
      <span>{formatLoc(total_loc)} LOC</span>
    </div>
  );
}

function Dot() {
  return <span aria-hidden="true" className="text-zinc-700">·</span>;
}
