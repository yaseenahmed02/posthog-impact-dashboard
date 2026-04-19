import type { Quadrant } from "@/lib/types";

/** Fraction of axis range to pad beyond observed min/max (unused with fixed axes). */
export const AXIS_PAD_FRACTION = 0.1;

/** Y-axis is leverage percentile, clamped to [0, 100]. */
export const Y_AXIS_DOMAIN: [number, number] = [0, 100];

/** X-axis is output-volume percentile (evenly distributed, not log-z), clamped to [0, 100]. */
export const X_AXIS_DOMAIN: [number, number] = [0, 100];

/** Horizontal midline (= median leverage percentile). */
export const LEVERAGE_MIDLINE = 50;

/** Vertical midline (= median output percentile). */
export const OUTPUT_MIDLINE = 50;

/**
 * Screen-space corner each quadrant label anchors to.
 * "from" is the corner of the plot area in data coords; we then inset by a
 * small pixel offset so the label sits inside the quadrant, not on the border.
 */
export type QuadrantAnchor = {
  quadrant: Quadrant;
  label: string;
  /** Corner of the plot area this label hugs, in data coords. */
  xAnchor: "min" | "max";
  yAnchor: "min" | "max";
  /** SVG textAnchor — aligns the text horizontally relative to the anchor. */
  textAnchor: "start" | "end";
};

export const QUADRANT_ANCHORS: readonly QuadrantAnchor[] = [
  {
    quadrant: "quiet_multiplier",
    label: "Quiet Multipliers",
    xAnchor: "min",
    yAnchor: "max",
    textAnchor: "start",
  },
  {
    quadrant: "force_multiplier",
    label: "Force Multipliers",
    xAnchor: "max",
    yAnchor: "max",
    textAnchor: "end",
  },
  {
    quadrant: "heads_down_shipper",
    label: "Heads-Down Shippers",
    xAnchor: "max",
    yAnchor: "min",
    textAnchor: "end",
  },
  {
    quadrant: "noise",
    label: "Under-Indexed",
    xAnchor: "min",
    yAnchor: "min",
    textAnchor: "start",
  },
];

/** Pixel inset from the plot-area corner where the quadrant label sits. */
export const QUADRANT_LABEL_INSET_PX = 16;
