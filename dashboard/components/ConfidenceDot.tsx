"use client";

import * as React from "react";

import {
  HoverCard,
  HoverCardContent,
  HoverCardTrigger,
} from "@/components/ui/hover-card";
import type { Confidence } from "@/lib/types";
import { cn } from "@/lib/utils";

const CONFIDENCE_COLOR: Record<Confidence, string> = {
  high: "bg-emerald-500",
  limited: "bg-amber-500",
  insufficient: "bg-zinc-600",
};

const CONFIDENCE_LABEL: Record<Confidence, string> = {
  high: "High confidence",
  limited: "Limited data",
  insufficient: "Insufficient data",
};

/**
 * Small dot showing per-dimension confidence tier.
 * green = high (≥ threshold sample), amber = limited, gray = insufficient.
 * Hover reveals the exact reason string emitted by the pipeline.
 */
export function ConfidenceDot({
  confidence,
  reason,
  className,
}: {
  confidence: Confidence;
  reason: string;
  className?: string;
}) {
  return (
    <HoverCard openDelay={120} closeDelay={80}>
      <HoverCardTrigger asChild>
        <button
          type="button"
          aria-label={`${CONFIDENCE_LABEL[confidence]}: ${reason}`}
          className={cn(
            "inline-flex h-2 w-2 shrink-0 rounded-full transition-opacity",
            "hover:opacity-80 focus:outline-none",
            "focus-visible:ring-1 focus-visible:ring-offset-1 focus-visible:ring-zinc-500",
            CONFIDENCE_COLOR[confidence],
            className,
          )}
        />
      </HoverCardTrigger>
      <HoverCardContent side="top" align="center" className="w-64 text-xs">
        <div className="font-medium text-zinc-100">
          {CONFIDENCE_LABEL[confidence]}
        </div>
        <div className="mt-1 text-zinc-400">{reason}</div>
      </HoverCardContent>
    </HoverCard>
  );
}
