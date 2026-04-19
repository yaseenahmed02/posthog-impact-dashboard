"use client";

import * as React from "react";

import { DetailPanel } from "@/components/DetailPanel";
import { ImpactScatter } from "@/components/ImpactScatter";
import { LeadersStrip } from "@/components/LeadersStrip";
import { TopFive } from "@/components/TopFive";
import type { ImpactData } from "@/lib/types";

/**
 * Client-side wrapper around the three top-level sections (cards, scatter, detail panel).
 * Lives in its own file so the surrounding page can remain a server component — keeping
 * data.json's static import out of the client bundle where possible.
 */
export function DashboardClient({ data }: { data: ImpactData }) {
  const [selectedLogin, setSelectedLogin] = React.useState<string | null>(null);
  const engineersByLogin = React.useMemo(
    () => Object.fromEntries(data.engineers.map((e) => [e.login, e])),
    [data.engineers],
  );

  const handleOpenDetail = React.useCallback((login: string) => {
    setSelectedLogin(login);
  }, []);

  const handleOpenChange = React.useCallback((open: boolean) => {
    if (!open) setSelectedLogin(null);
  }, []);

  const selectedEngineer = selectedLogin
    ? engineersByLogin[selectedLogin] ?? null
    : null;

  return (
    <>
      <section
        aria-label="Top 5 engineers"
        className="relative z-10 space-y-4"
      >
        <div className="flex items-baseline justify-between gap-4">
          <h2 className="font-display text-2xl font-medium tracking-tight text-zinc-100">
            Top five
          </h2>
          <p className="text-xs text-zinc-500">
            Click any card to expand the full breakdown.
          </p>
        </div>
        <TopFive
          top5Logins={data.top5}
          engineersByLogin={engineersByLogin}
          dimensionsMeta={data.dimensions}
          thesisGlossary={data.methodology.glossary.theses}
          onOpenDetail={handleOpenDetail}
        />
      </section>

      <section
        aria-label="Leaders by dimension"
        className="relative z-10 hidden lg:block"
      >
        <LeadersStrip engineers={data.engineers} dimensionsMeta={data.dimensions} />
      </section>

      <section aria-label="Impact scatter plot" className="relative z-10 space-y-4">
        <div className="flex items-baseline justify-between gap-4">
          <h2 className="font-display text-2xl font-medium tracking-tight text-zinc-100">
            Leverage vs. output
          </h2>
          <p className="max-w-md text-xs text-zinc-500">
            Top-left is the thesis: quiet multipliers — high leverage, modest
            shipped volume — shown in PostHog orange.
          </p>
        </div>
        <ImpactScatter
          points={data.scatter}
          engineersByLogin={engineersByLogin}
          quadrantGlossary={data.methodology.glossary.quadrants}
          top5Logins={data.top5}
        />
      </section>

      <DetailPanel
        engineer={selectedEngineer}
        dimensionsMeta={data.dimensions}
        open={selectedEngineer !== null}
        onOpenChange={handleOpenChange}
      />
    </>
  );
}
