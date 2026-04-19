import { DashboardClient } from "@/components/DashboardClient";
import { MethodologyLink } from "@/components/MethodologyLink";
import type { ImpactData } from "@/lib/types";
import dataJson from "@/public/data.json";

const data = dataJson as unknown as ImpactData;

export default function HomePage() {
  const windowStart = formatWindowDate(data.meta.window_start);
  const windowEnd = formatWindowDate(data.meta.window_end);

  return (
    <main className="relative mx-auto flex w-full max-w-[1440px] flex-1 flex-col gap-10 px-6 py-8 md:px-10 md:py-12">
      <header className="relative z-10 flex flex-col gap-6">
        <div className="flex items-start justify-between gap-6">
          <div className="space-y-1.5">
            <div className="font-mono text-[11px] uppercase tracking-[0.18em] text-zinc-500">
              {data.meta.repo} · {data.meta.window_days} days
            </div>
            <h1 className="font-display text-5xl font-medium leading-[1.05] tracking-tight text-zinc-50 md:text-6xl">
              Engineer impact,
              <br />
              beyond PR count.
            </h1>
          </div>
          <MethodologyLink className="shrink-0" />
        </div>
        <div className="flex flex-wrap items-center gap-x-8 gap-y-2 text-xs text-zinc-500">
          <HeaderStat label="window">
            <span className="font-mono tabular-nums text-zinc-300">
              {windowStart} → {windowEnd}
            </span>
          </HeaderStat>
          <HeaderStat label="engineers ranked">
            <span className="font-mono tabular-nums text-zinc-300">
              {data.meta.engineer_count}
            </span>
          </HeaderStat>
          <HeaderStat label="via org members">
            <span className="font-mono tabular-nums text-zinc-300">
              {data.meta.identification.org_member_count}
            </span>
          </HeaderStat>
          <HeaderStat label="via activity heuristic">
            <span className="font-mono tabular-nums text-zinc-300">
              {data.meta.identification.heuristic_added_count}
            </span>
          </HeaderStat>
          <HeaderStat label="bots excluded">
            <span className="font-mono tabular-nums text-zinc-300">
              {data.meta.identification.bots_excluded.length}
            </span>
          </HeaderStat>
        </div>
        <p className="max-w-2xl text-sm text-zinc-400">
          Five dimensions computed from public GitHub data — leverage, blast
          radius, judgment, gravity, and review capital. Every number you see
          is hoverable for its formula and the raw signals that produced it.
        </p>
      </header>

      <DashboardClient data={data} />

      <footer className="relative z-10 mt-auto border-t border-zinc-900 pt-6 text-xs text-zinc-500">
        Generated{" "}
        <span className="font-mono text-zinc-400">
          {formatWindowDate(data.meta.generated_at)}
        </span>
        . Full formulas and caveats on the{" "}
        <MethodologyLink className="inline" /> page.
      </footer>
    </main>
  );
}

function HeaderStat({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-600">
        {label}
      </span>
      {children}
    </div>
  );
}

function formatWindowDate(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleDateString("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso;
  }
}
