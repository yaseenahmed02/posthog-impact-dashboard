"use client";

import { Info } from "lucide-react";
import * as React from "react";

import {
  HoverCard,
  HoverCardContent,
  HoverCardTrigger,
} from "@/components/ui/hover-card";
import { cn } from "@/lib/utils";

/**
 * Small info icon (lucide Info, size 12, muted zinc) that reveals content on hover.
 * Mandatory visual cue next to every score, metric bar, and composite number.
 *
 * Pass the hover content as `children`.
 */
export function InfoHoverIcon({
  children,
  className,
  side = "top",
  align = "center",
  ariaLabel = "More details",
}: {
  children: React.ReactNode;
  className?: string;
  side?: "top" | "right" | "bottom" | "left";
  align?: "start" | "center" | "end";
  ariaLabel?: string;
}) {
  return (
    <HoverCard openDelay={100} closeDelay={80}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          aria-label={ariaLabel}
          className={cn(
            "inline-flex items-center justify-center rounded-sm text-zinc-600",
            "transition-colors hover:text-zinc-300 focus:outline-none",
            "focus-visible:ring-1 focus-visible:ring-zinc-500",
            className,
          )}
        >
          <Info size={12} strokeWidth={2} />
        </button>
      </HoverCardTrigger>
      <HoverCardContent side={side} align={align} className="w-96">
        {children}
      </HoverCardContent>
    </HoverCard>
  );
}
