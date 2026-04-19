import { ArrowLeft } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import * as React from "react";

import dataJson from "@/public/data.json";
import {
  DIMENSION_ORDER,
  QUADRANT_LABELS,
  type DimensionMeta,
  type ImpactData,
  type Quadrant,
  type V2Signal,
  type WhatsMissing,
} from "@/lib/types";

import { ConfidenceThresholdTable } from "./_confidence-table";

const data = dataJson as unknown as ImpactData;

export const metadata: Metadata = {
  title: "Methodology — PostHog Engineer Impact",
  description:
    "Full derivation of the five-dimensional impact ranking: formulas, confidence tiers, quadrant glossary, and what this analysis cannot see from public GitHub data.",
};

export default function MethodologyPage() {
  const { meta, methodology, dimensions } = data;
  return (
    <main className="relative mx-auto flex w-full max-w-3xl flex-col gap-16 px-6 py-16 sm:px-10 sm:py-20">
      <PageHeader
        generatedAt={meta.generated_at}
        windowStart={meta.window_start}
        windowEnd={meta.window_end}
      />

      <Section title="The short version">
        <div className="flex flex-col gap-4 text-[14px] leading-relaxed text-zinc-300">
          <p>
            We rank engineers on PostHog/posthog over 90 days across five
            dimensions computed from public GitHub data. Each dimension answers
            a different question about engineering impact — not &ldquo;how many
            PRs?&rdquo; but &ldquo;do your teammates ship better because of
            you?&rdquo;, &ldquo;is what you ship load-bearing?&rdquo;,
            &ldquo;does it stay shipped?&rdquo;, &ldquo;are you reliably
            present?&rdquo;, and &ldquo;does the org trust your review?&rdquo;
          </p>
          <p>
            Every engineer&apos;s raw score on each dimension is converted to a
            percentile rank across the cohort. The composite on each card is
            the unweighted mean of those five percentiles — no magic weights.
            The scatter plot exists to surface the people the composite alone
            would miss: quiet multipliers in the top-left, who have high
            leverage despite modest shipping volume.
          </p>
          <p className="text-zinc-400">{methodology.summary}</p>
        </div>
      </Section>

      <Section
        title="How to read the dashboard"
        subtitle="Every number on the main page is hoverable. Hovers reveal the formula, the engineer's raw signal values substituted in, and the sample-size confidence tier."
      >
        <ul className="flex list-disc flex-col gap-3 pl-5 text-[13px] leading-relaxed text-zinc-300">
          <li>
            <span className="font-display text-zinc-100">Top-5 cards</span> show
            composite percentile and a row-by-row breakdown of all five
            dimensions. A colored dot next to each bar indicates how much data
            went into that score: green = high confidence, amber = limited,
            gray = insufficient. Click any card to open a full breakdown with
            linked exemplars.
          </li>
          <li>
            <span className="font-display text-zinc-100">Scatter plot</span>{" "}
            maps leverage (Y) against output volume (X), both as percentiles.
            Top-5 engineers are labeled; everyone else is a dot. Orange dots
            are &ldquo;quiet multipliers&rdquo; — high leverage despite modest
            volume. Each quadrant label is hoverable for its definition.
          </li>
          <li>
            <span className="font-display text-zinc-100">Hover any number</span>{" "}
            for its formula substituted with that engineer&apos;s raw inputs.
            This page is the deep reference; the main page is the lookup.
          </li>
        </ul>
      </Section>

      <Section title="The five dimensions">
        <div className="flex flex-col gap-10">
          {DIMENSION_ORDER.map((name) => (
            <DimensionBlock key={name} meta={dimensions[name]} />
          ))}
        </div>
      </Section>

      <Section title="Composite & confidence tiers">
        <CompositeExplanation />
      </Section>

      <Section title="Quadrant glossary">
        <QuadrantGlossary
          glossary={methodology.glossary.quadrants}
        />
      </Section>

      <Section
        title="What we can't see from public data"
        subtitle="This analysis is limited to what GitHub exposes. A production engineer-impact product would pull the signals below — this subsection is the editorial roadmap for that product."
      >
        <WhatsMissingList items={methodology.whats_missing} />
      </Section>

      <Section title="v2 signals">
        <V2SignalsList items={methodology.v2_signals} />
      </Section>

      <Section title="Identification methodology">
        <IdentificationBlock meta={meta} />
      </Section>

      <Footer />
    </main>
  );
}

function PageHeader({
  generatedAt,
  windowStart,
  windowEnd,
}: {
  generatedAt: string;
  windowStart: string;
  windowEnd: string;
}) {
  return (
    <header className="flex flex-col gap-4 border-b border-zinc-800 pb-10">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-zinc-500 transition-colors hover:text-zinc-200"
      >
        <ArrowLeft className="h-3 w-3" aria-hidden="true" />
        <span>Back to dashboard</span>
      </Link>
      <h1 className="font-display text-5xl leading-tight text-zinc-100 sm:text-6xl">
        Methodology
      </h1>
      <p className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">
        Window {formatDate(windowStart)} → {formatDate(windowEnd)} ·
        Generated {formatDate(generatedAt)}
      </p>
    </header>
  );
}

function Section({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-5 border-t border-zinc-800 pt-10 first-of-type:border-t-0 first-of-type:pt-0">
      <div className="flex flex-col gap-2">
        <h2 className="font-display text-2xl leading-tight text-zinc-100 sm:text-3xl">
          {title}
        </h2>
        {subtitle ? (
          <p className="text-[13px] leading-relaxed text-zinc-400">{subtitle}</p>
        ) : null}
      </div>
      {children}
    </section>
  );
}

const DIMENSION_PLAIN_ENGLISH: Record<string, { headline: string; body: string }> = {
  leverage: {
    headline: "Your teammates ship better because of you.",
    body:
      "High leverage means you amplify other engineers' work. Not just volume of reviews — " +
      "reviews that actually change the outcome before merge, your code getting built on by " +
      "others, and explicit references to your PRs from later work. The opposite is a " +
      "heads-down shipper — fine engineer, but their teammates would ship the same PRs without them.",
  },
  blast: {
    headline: "The weight of what you ship.",
    body:
      "Blast Radius asks how load-bearing your contributions are. Editing files that lots of " +
      "other PRs also touch counts more than editing edges no one else sees. Owning whole " +
      "subsystems (top-1 or top-2 author in a directory) counts more than drive-by edits. " +
      "Landing a 500+-line refactor without a revert or hotfix chain counts for a lot.",
  },
  judgment: {
    headline: "Your work stays shipped.",
    body:
      "Judgment measures craft and restraint. Were your PRs reverted within 30 days? Did they " +
      "pass review without rounds of change-requested? Did the same files get hotfixed shortly " +
      "after your PR landed? Low numbers on all three are the signal of a careful engineer. " +
      "Engineers with fewer than 3 merged PRs get a neutral score here — too little to judge.",
  },
  gravity: {
    headline: "You're reliably present, not a drive-by.",
    body:
      "Gravity separates sustained engagement from burst contribution. Regular weekly activity " +
      "beats a single-week blitz. Returning to the same area over months suggests ownership. " +
      "Closing issues that other people filed (not your own fresh bug reports) means you're " +
      "picking up work, not just filing and solving your own checklist.",
  },
  review_capital: {
    headline: "The org trusts your eye.",
    body:
      "The standout signal. Build a directed graph where an edge A→B means A reviewed B's PR. " +
      "Run PageRank on it. A high PageRank means the senior engineers whose reviews matter keep " +
      "pulling you into their PRs — which is the most honest trust signal GitHub can produce. " +
      "You can't farm this by volume; it's conferred by who chooses to review with you.",
  },
};

function DimensionBlock({ meta }: { meta: DimensionMeta }) {
  const signalEntries = Object.entries(meta.signal_descriptions);
  const prose = DIMENSION_PLAIN_ENGLISH[meta.name];
  return (
    <article className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h3 className="font-display text-xl leading-tight text-zinc-100">
          {meta.label}
        </h3>
        <p className="text-[13px] text-zinc-400">{meta.one_liner}</p>
      </div>

      {prose ? (
        <div className="flex flex-col gap-2 border-l-2 border-zinc-800 pl-4">
          <p className="font-display text-[15px] leading-snug text-zinc-100">
            {prose.headline}
          </p>
          <p className="text-[13px] leading-relaxed text-zinc-400">
            {prose.body}
          </p>
        </div>
      ) : null}

      <div className="flex flex-col gap-2">
        <div className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
          Formula
        </div>
        <div className="rounded border border-zinc-800 bg-zinc-900 px-4 py-3 font-mono text-[12px] leading-relaxed text-zinc-300">
          {meta.formula_string}
        </div>
      </div>

      {signalEntries.length > 0 ? (
        <div className="flex flex-col gap-2">
          <div className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
            What each term means
          </div>
          <dl className="flex flex-col gap-2">
            {signalEntries.map(([key, description]) => (
              <div
                key={key}
                className="grid grid-cols-[minmax(0,180px)_1fr] gap-4 border-b border-zinc-900 py-2 last:border-b-0"
              >
                <dt className="font-mono text-[11px] text-zinc-400">{key}</dt>
                <dd className="text-[12px] leading-relaxed text-zinc-300">
                  {description}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
    </article>
  );
}

function CompositeExplanation() {
  return (
    <div className="flex flex-col gap-5">
      <p className="text-[13px] leading-relaxed text-zinc-300">
        Every dimension score is converted to a percentile rank within the
        cohort. The composite is the unweighted mean of the five percentiles.
        Showing percentiles rather than raw numbers normalizes across
        dimensions that have different units.
      </p>

      <div className="rounded border border-zinc-800 bg-zinc-900 px-4 py-3 font-mono text-[12px] leading-relaxed text-zinc-300">
        composite = mean(percentile(leverage), percentile(blast),
        percentile(judgment), percentile(gravity),
        percentile(review_capital))
      </div>

      <p className="text-[13px] leading-relaxed text-zinc-300">
        Percentile ranks don&apos;t expose sample size, so each dimension score
        also carries a confidence tier. A dimension is marked
        <span className="mx-1 inline-block rounded-sm border border-zinc-700 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-zinc-300">
          high
        </span>
        when the sample meets the threshold below, otherwise
        <span className="mx-1 inline-block rounded-sm border border-zinc-700 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-zinc-300">
          limited
        </span>
        or
        <span className="mx-1 inline-block rounded-sm border border-zinc-700 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-zinc-300">
          insufficient
        </span>
        .
      </p>

      <ConfidenceThresholdTable />
    </div>
  );
}

function QuadrantGlossary({
  glossary,
}: {
  glossary: Record<Quadrant, string>;
}) {
  const quadrants: Quadrant[] = [
    "quiet_multiplier",
    "force_multiplier",
    "heads_down_shipper",
    "noise",
  ];
  return (
    <div className="flex flex-col gap-5">
      {quadrants.map((quadrant) => (
        <article key={quadrant} className="flex flex-col gap-1.5">
          <h3 className="font-display text-lg leading-tight text-zinc-100">
            {QUADRANT_LABELS[quadrant]}
          </h3>
          <p className="text-[13px] leading-relaxed text-zinc-400">
            {glossary[quadrant]}
          </p>
        </article>
      ))}
    </div>
  );
}

function WhatsMissingList({ items }: { items: WhatsMissing[] }) {
  return (
    <ul className="flex flex-col gap-5">
      {items.map((item) => (
        <li key={item.title} className="flex flex-col gap-1.5">
          <h3 className="font-display text-lg leading-tight text-zinc-100">
            {item.title}
          </h3>
          <p className="text-[13px] leading-relaxed text-zinc-400">
            {item.body}
          </p>
        </li>
      ))}
    </ul>
  );
}

function V2SignalsList({ items }: { items: V2Signal[] }) {
  return (
    <ul className="flex flex-col gap-5">
      {items.map((item) => (
        <li key={item.name} className="flex flex-col gap-1.5">
          <h3 className="font-display text-lg leading-tight text-zinc-100">
            {item.name}
          </h3>
          <p className="text-[13px] leading-relaxed text-zinc-400">
            {item.reason}
          </p>
        </li>
      ))}
    </ul>
  );
}

function IdentificationBlock({ meta }: { meta: ImpactData["meta"] }) {
  const { identification } = meta;
  const suspected = identification.suspected_automation;
  return (
    <div className="flex flex-col gap-5">
      <p className="text-[13px] leading-relaxed text-zinc-300">
        {identification.org_member_count} engineers from
        {" "}
        <span className="font-mono text-zinc-200">/orgs/PostHog/members</span>,
        {" "}
        {identification.heuristic_added_count} added by the activity heuristic
        (≥ 5 merged PRs in the window), and {identification.bots_excluded.length}
        {" "}
        bot accounts excluded. Total ranked: {meta.engineer_count}.
      </p>

      {identification.bots_excluded.length > 0 ? (
        <div className="flex flex-col gap-2">
          <div className="text-[10px] uppercase tracking-wider text-zinc-500">
            Bots excluded
          </div>
          <ul className="flex flex-wrap gap-1.5">
            {identification.bots_excluded.map((bot) => (
              <li
                key={bot}
                className="rounded border border-zinc-800 bg-zinc-900 px-2 py-1 font-mono text-[11px] text-zinc-300"
              >
                {bot}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {suspected && Object.keys(suspected).length > 0 ? (
        <SuspectedAutomation suspected={suspected} />
      ) : null}
    </div>
  );
}

function SuspectedAutomation({
  suspected,
}: {
  suspected: Record<string, string>;
}) {
  return (
    <div className="flex flex-col gap-2 rounded border border-zinc-800 bg-zinc-900 px-4 py-3">
      <div className="text-[10px] uppercase tracking-wider text-zinc-500">
        Suspected automation
      </div>
      <ul className="flex flex-col gap-1.5">
        {Object.entries(suspected).map(([login, reason]) => (
          <li key={login} className="flex flex-col gap-0.5">
            <span className="font-mono text-[12px] text-zinc-200">
              {login}
            </span>
            <span className="text-[11px] leading-relaxed text-zinc-400">
              {reason}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Footer() {
  return (
    <footer className="border-t border-zinc-800 pt-8">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-zinc-500 transition-colors hover:text-zinc-200"
      >
        <ArrowLeft className="h-3 w-3" aria-hidden="true" />
        <span>Back to dashboard</span>
      </Link>
    </footer>
  );
}

function formatDate(iso: string): string {
  try {
    const date = new Date(iso);
    return date.toISOString().slice(0, 10);
  } catch {
    return iso;
  }
}
