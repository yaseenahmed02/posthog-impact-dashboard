"use client";

import * as React from "react";

import {
  HoverCard,
  HoverCardContent,
  HoverCardTrigger,
} from "@/components/ui/hover-card";
import type { Quadrant } from "@/lib/types";
import { cn } from "@/lib/utils";

import {
  QUADRANT_ANCHORS,
  QUADRANT_LABEL_INSET_PX,
  type QuadrantAnchor,
} from "./constants";
import type { PlotAreaRect } from "./PlotAreaReporter";

/**
 * Positions four pale Fraunces-display quadrant labels in each corner of the
 * plot area. Each label is a HoverCard trigger — on hover it shows the
 * quadrant's glossary definition.
 *
 * Positioned as an absolutely-placed HTML layer over the chart SVG so we can
 * use Radix HoverCard (which requires HTML elements, not SVG).
 */
export function QuadrantLabels({
  plotArea,
  glossary,
}: {
  plotArea: PlotAreaRect | null;
  glossary: Record<Quadrant, string>;
}) {
  if (!plotArea || plotArea.width <= 0 || plotArea.height <= 0) return null;

  return (
    <div
      aria-hidden="false"
      className="pointer-events-none absolute inset-0 z-10"
    >
      {QUADRANT_ANCHORS.map((anchor) => (
        <QuadrantLabel
          key={anchor.quadrant}
          anchor={anchor}
          plotArea={plotArea}
          glossary={glossary[anchor.quadrant]}
        />
      ))}
    </div>
  );
}

function QuadrantLabel({
  anchor,
  plotArea,
  glossary,
}: {
  anchor: QuadrantAnchor;
  plotArea: PlotAreaRect;
  glossary: string;
}) {
  const position = computeCornerPosition(anchor, plotArea);

  return (
    <div
      className="pointer-events-auto absolute"
      style={{ left: position.left, top: position.top }}
    >
      <HoverCard openDelay={120} closeDelay={80}>
        <HoverCardTrigger asChild>
          <button
            type="button"
            className={cn(
              "font-display text-[13px] font-semibold uppercase tracking-wider text-zinc-700",
              "hover:text-zinc-500 transition-colors",
              "focus:outline-none focus-visible:ring-1 focus-visible:ring-zinc-500 rounded-sm",
              "whitespace-nowrap",
              anchor.textAnchor === "end" ? "-translate-x-full" : "",
              anchor.yAnchor === "min" ? "-translate-y-full" : "",
            )}
          >
            {anchor.label}
          </button>
        </HoverCardTrigger>
        <HoverCardContent
          side={anchor.yAnchor === "max" ? "bottom" : "top"}
          align={anchor.xAnchor === "max" ? "end" : "start"}
          className="w-72"
        >
          <div className="font-display text-sm font-semibold text-zinc-100">
            {anchor.label}
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
            {glossary}
          </p>
        </HoverCardContent>
      </HoverCard>
    </div>
  );
}

function computeCornerPosition(
  anchor: QuadrantAnchor,
  plotArea: PlotAreaRect,
): { left: number; top: number } {
  const inset = QUADRANT_LABEL_INSET_PX;

  // Left/top pixel offsets from the chart-container origin, inside the plot area,
  // pulled inward by the inset so the label sits visually within the quadrant.
  const left =
    anchor.xAnchor === "min"
      ? plotArea.x + inset
      : plotArea.x + plotArea.width - inset;
  const top =
    anchor.yAnchor === "max"
      ? plotArea.y + inset
      : plotArea.y + plotArea.height - inset;

  return { left, top };
}
