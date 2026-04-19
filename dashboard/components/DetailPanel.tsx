"use client";

import { ArrowUpRight } from "lucide-react";
import Image from "next/image";
import * as React from "react";

import { ConfidenceDot } from "@/components/ConfidenceDot";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  DIMENSION_LABELS,
  DIMENSION_ORDER,
  type DimensionMeta,
  type DimensionName,
  type DimensionScore,
  type Engineer,
  type Exemplar,
} from "@/lib/types";
import { formatPercentile } from "@/lib/utils";

/**
 * Sheet-based per-engineer detail panel. Slides in from the right when a card
 * is clicked. Renders the engineer's thesis, composite, five dimension sections
 * (with formulas, signals, and exemplars), and their dominant subsystems.
 *
 * All external exemplar URLs open in a new tab with rel="noopener noreferrer".
 */
export function DetailPanel({
  engineer,
  dimensionsMeta,
  open,
  onOpenChange,
}: {
  engineer: Engineer | null;
  dimensionsMeta: Record<DimensionName, DimensionMeta>;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  // Radix Dialog requires a DialogTitle for accessibility; only mount the
  // SheetContent when we actually have an engineer to render (which guarantees
  // the title below).
  const isOpen = open && engineer != null;
  return (
    <Sheet open={isOpen} onOpenChange={onOpenChange}>
      <SheetContent className="overflow-y-auto px-8 py-10">
        {engineer ? (
          <DetailBody engineer={engineer} dimensionsMeta={dimensionsMeta} />
        ) : null}
      </SheetContent>
    </Sheet>
  );
}

function DetailBody({
  engineer,
  dimensionsMeta,
}: {
  engineer: Engineer;
  dimensionsMeta: Record<DimensionName, DimensionMeta>;
}) {
  const highConfidenceCount = DIMENSION_ORDER.filter(
    (d) => engineer.scores[d].confidence === "high",
  ).length;
  const subsystems = extractDominantSubsystems(engineer);

  return (
    <div className="flex flex-col gap-10">
      <Header
        engineer={engineer}
        highConfidenceCount={highConfidenceCount}
      />

      <div className="flex flex-col gap-10">
        {DIMENSION_ORDER.map((dimension) => (
          <DimensionSection
            key={dimension}
            dimension={dimension}
            meta={dimensionsMeta[dimension]}
            score={engineer.scores[dimension]}
          />
        ))}
      </div>

      {subsystems.length > 0 ? (
        <SubsystemsSection subsystems={subsystems} />
      ) : null}
    </div>
  );
}

function Header({
  engineer,
  highConfidenceCount,
}: {
  engineer: Engineer;
  highConfidenceCount: number;
}) {
  return (
    <header className="flex flex-col gap-4 pr-8">
      <div className="flex items-start gap-4">
        <Image
          src={engineer.avatar_url}
          alt={`${engineer.login} avatar`}
          width={48}
          height={48}
          unoptimized
          className="flex-shrink-0 rounded-full border border-zinc-800 bg-zinc-900"
        />
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <SheetTitle asChild>
            <h2 className="font-display text-2xl leading-tight text-zinc-100">
              @{engineer.login}
            </h2>
          </SheetTitle>
          <SheetDescription asChild>
            <p className="text-[13px] leading-snug text-zinc-400">
              {engineer.thesis}
            </p>
          </SheetDescription>
        </div>
      </div>

      <div className="flex flex-col gap-1.5 border-t border-zinc-800 pt-4">
        <div className="flex items-baseline gap-2">
          <span className="font-mono text-5xl leading-none tabular-nums text-zinc-100">
            {formatPercentile(engineer.composite_percentile)}
          </span>
          <span className="text-[11px] uppercase tracking-wider text-zinc-500">
            composite percentile
          </span>
        </div>
        <p className="text-[11px] text-zinc-500">
          High-confidence dimensions: {highConfidenceCount} of 5
          {engineer.composite_confidence_note
            ? ` · ${engineer.composite_confidence_note}`
            : ""}
        </p>
      </div>
    </header>
  );
}

function DimensionSection({
  dimension,
  meta,
  score,
}: {
  dimension: DimensionName;
  meta: DimensionMeta;
  score: DimensionScore;
}) {
  return (
    <section className="flex flex-col gap-4 border-t border-zinc-800 pt-8">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h3 className="font-display text-lg leading-tight text-zinc-100">
            {DIMENSION_LABELS[dimension]}
          </h3>
          <p className="text-[12px] text-zinc-500">{meta.one_liner}</p>
        </div>
        <div className="flex items-center gap-2">
          <ConfidenceDot
            confidence={score.confidence}
            reason={score.confidence_reason}
          />
          <span className="font-mono text-2xl tabular-nums text-zinc-100">
            {formatPercentile(score.percentile)}
          </span>
          <span className="text-[10px] uppercase tracking-wider text-zinc-500">
            pct
          </span>
        </div>
      </div>

      <p className="text-[11px] leading-relaxed text-zinc-500">
        {score.confidence_reason}
      </p>

      <FormulaBlock
        formula={meta.formula_string}
        signals={score.signals}
      />

      <SignalsTable signals={score.signals} />

      {score.exemplars.length > 0 ? (
        <ExemplarsList exemplars={score.exemplars.slice(0, 3)} />
      ) : null}
    </section>
  );
}

function FormulaBlock({
  formula,
  signals,
}: {
  formula: string;
  signals: Record<string, number>;
}) {
  const substituted = substituteSignals(formula, signals);
  return (
    <div className="flex flex-col gap-2">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500">
        Formula
      </div>
      <div className="rounded border border-zinc-800 bg-zinc-900 px-3 py-2 font-mono text-[11px] leading-relaxed text-zinc-300">
        {formula}
      </div>
      {substituted && substituted !== formula ? (
        <div className="rounded border border-zinc-800 bg-zinc-900/50 px-3 py-2 font-mono text-[11px] leading-relaxed text-zinc-400">
          {substituted}
        </div>
      ) : null}
    </div>
  );
}

function SignalsTable({ signals }: { signals: Record<string, number> }) {
  const entries = Object.entries(signals);
  if (entries.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500">
        Signals
      </div>
      <dl className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2">
        {entries.map(([key, value]) => (
          <div
            key={key}
            className="flex justify-between gap-3 border-b border-zinc-900 py-1 font-mono text-[11px]"
          >
            <dt className="truncate text-zinc-400">{key}</dt>
            <dd className="text-zinc-100 tabular-nums">
              {formatSignalValue(value)}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function ExemplarsList({ exemplars }: { exemplars: Exemplar[] }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500">
        Exemplars
      </div>
      <ul className="flex flex-col gap-1.5">
        {exemplars.map((exemplar, idx) => (
          <li key={`${exemplar.kind}-${idx}`}>
            <ExemplarRow exemplar={exemplar} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function ExemplarRow({ exemplar }: { exemplar: Exemplar }) {
  const numberSummary = summarizeNumbers(exemplar.numbers);
  const kindLabel = exemplar.kind.replace(/_/g, " ");

  const content = (
    <div className="flex items-start justify-between gap-3 rounded border border-zinc-800 bg-zinc-900/40 px-3 py-2 transition-colors hover:border-zinc-700">
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-[10px] uppercase tracking-wider text-zinc-500">
          {kindLabel}
        </span>
        <span className="truncate text-[12px] text-zinc-200">
          {exemplar.label}
        </span>
        {numberSummary ? (
          <span className="font-mono text-[10px] tabular-nums text-zinc-500">
            {numberSummary}
          </span>
        ) : null}
      </div>
      {exemplar.url ? (
        <ArrowUpRight
          className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 text-zinc-500"
          aria-hidden="true"
        />
      ) : null}
    </div>
  );

  if (!exemplar.url) {
    return content;
  }
  return (
    <a
      href={exemplar.url}
      target="_blank"
      rel="noopener noreferrer"
      className="block focus:outline-none focus-visible:ring-1 focus-visible:ring-zinc-500"
    >
      {content}
    </a>
  );
}

function SubsystemsSection({
  subsystems,
}: {
  subsystems: DominantSubsystem[];
}) {
  return (
    <section className="flex flex-col gap-3 border-t border-zinc-800 pt-8">
      <h3 className="font-display text-lg leading-tight text-zinc-100">
        Subsystems they dominate
      </h3>
      <ul className="flex flex-col gap-1.5">
        {subsystems.map((subsystem) => (
          <li
            key={subsystem.label}
            className="flex items-center justify-between gap-3 rounded border border-zinc-800 bg-zinc-900/40 px-3 py-2"
          >
            <span className="font-mono text-[12px] text-zinc-200">
              {subsystem.label}/
            </span>
            <span className="font-mono text-[10px] tabular-nums text-zinc-500">
              {subsystem.summary}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

interface DominantSubsystem {
  label: string;
  summary: string;
}

function extractDominantSubsystems(engineer: Engineer): DominantSubsystem[] {
  const gravity = engineer.scores.gravity;
  if (!gravity) return [];
  return gravity.exemplars
    .filter((e) => e.kind === "consistent_area" && e.label)
    .slice(0, 5)
    .map((e) => ({
      label: e.label,
      summary: summarizeNumbers(e.numbers) || "",
    }));
}

function substituteSignals(
  formula: string,
  signals: Record<string, number>,
): string {
  const entries = Object.entries(signals).sort(
    ([a], [b]) => b.length - a.length,
  );
  let result = formula;
  for (const [key, value] of entries) {
    const pattern = new RegExp(`\\b${escapeRegex(key)}\\b`, "g");
    result = result.replace(pattern, formatSignalValue(value));
  }
  return result === formula ? "" : result;
}

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function summarizeNumbers(numbers: Record<string, number>): string {
  const entries = Object.entries(numbers);
  if (entries.length === 0) return "";
  return entries
    .map(([key, value]) => `${key}=${formatSignalValue(value)}`)
    .join(" · ");
}

function formatSignalValue(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (Number.isInteger(value) && Math.abs(value) < 1e6) {
    return value.toLocaleString("en-US");
  }
  if (Math.abs(value) >= 1000) {
    return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
  }
  return value.toFixed(3);
}
