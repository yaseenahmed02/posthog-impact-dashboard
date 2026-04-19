"use client";

import * as React from "react";

import { EngineerCard } from "@/components/EngineerCard";
import type { DimensionMeta, DimensionName, Engineer } from "@/lib/types";

/**
 * Top-level strip of top-5 engineer cards. Renders a responsive grid:
 * 1 column on mobile, 2 on md, 3 on lg, 5 on xl. The leader (#1) retains its
 * visual weight through typography inside EngineerCard, not via grid span.
 */
export function TopFive({
  top5Logins,
  engineersByLogin,
  dimensionsMeta,
  thesisGlossary,
  onOpenDetail,
}: {
  top5Logins: string[];
  engineersByLogin: Record<string, Engineer>;
  dimensionsMeta: Record<DimensionName, DimensionMeta>;
  thesisGlossary: Record<string, string>;
  onOpenDetail: (login: string) => void;
}) {
  const cards = buildTopCards(top5Logins, engineersByLogin);

  if (cards.length === 0) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-8 text-center text-sm text-zinc-500">
        No top-ranked engineers were found for this window.
      </div>
    );
  }

  return (
    <section
      aria-label="Top 5 engineers by composite impact percentile"
      className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
    >
      {cards.map(({ engineer, rank }) => (
        <EngineerCard
          key={engineer.login}
          engineer={engineer}
          rank={rank}
          dimensionsMeta={dimensionsMeta}
          thesisGlossary={thesisGlossary}
          onOpenDetail={onOpenDetail}
        />
      ))}
    </section>
  );
}

/**
 * Resolve logins to engineer records. Silently drops unknown logins (shouldn't
 * happen given the pipeline contract), and preserves the order given in top5.
 */
function buildTopCards(
  top5Logins: string[],
  engineersByLogin: Record<string, Engineer>,
): Array<{ engineer: Engineer; rank: number }> {
  const cards: Array<{ engineer: Engineer; rank: number }> = [];
  top5Logins.forEach((login, index) => {
    const engineer = engineersByLogin[login];
    if (engineer) {
      cards.push({ engineer, rank: index + 1 });
    }
  });
  return cards;
}
