import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import * as React from "react";

import { cn } from "@/lib/utils";

/**
 * Persistent "Methodology" link for the main-page header. The plan requires
 * this to be visible without scrolling so a reader can reach the full writeup
 * in under three seconds.
 *
 * Styled as a small uppercase mono link, zinc-400 default, zinc-100 on hover,
 * with a small arrow icon (lucide ArrowUpRight) to the right.
 */
export function MethodologyLink({ className }: { className?: string }) {
  return (
    <Link
      href="/methodology"
      className={cn(
        "inline-flex items-center gap-1.5 font-mono text-[11px] uppercase",
        "tracking-wider text-zinc-400 transition-colors hover:text-zinc-100",
        "focus:outline-none focus-visible:text-zinc-100",
        "focus-visible:ring-1 focus-visible:ring-zinc-500",
        className,
      )}
    >
      <span>Methodology</span>
      <ArrowUpRight
        className="h-3 w-3"
        strokeWidth={2}
        aria-hidden="true"
      />
    </Link>
  );
}
