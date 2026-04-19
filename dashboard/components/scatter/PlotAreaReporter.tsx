"use client";

import * as React from "react";
import { usePlotArea } from "recharts";

export interface PlotAreaRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * Tiny helper component rendered inside a recharts chart. Its sole job is to
 * read the current plot-area rect via the `usePlotArea` hook and lift it into
 * the parent so HTML overlays (quadrant labels, top-5 labels) can be positioned
 * in screen coordinates.
 *
 * Renders nothing visible.
 */
export function PlotAreaReporter({
  onChange,
}: {
  onChange: (rect: PlotAreaRect) => void;
}): null {
  const plotArea = usePlotArea();
  const { x, y, width, height } = plotArea ?? {};

  React.useEffect(() => {
    if (x == null || y == null || width == null || height == null) return;
    onChange({ x, y, width, height });
  }, [x, y, width, height, onChange]);

  return null;
}
