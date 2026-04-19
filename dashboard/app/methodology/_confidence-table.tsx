import * as React from "react";

/**
 * Confidence-threshold table rendered on the methodology page.
 * Values are derived from the plan's per-dimension sample-size rules.
 */

interface ThresholdRow {
  dimension: string;
  high: string;
  limited: string;
  insufficient: string;
}

const CONFIDENCE_THRESHOLDS: ThresholdRow[] = [
  {
    dimension: "Leverage",
    high: "≥ 5 reviews given",
    limited: "1–4 reviews",
    insufficient: "0 reviews",
  },
  {
    dimension: "Blast Radius",
    high: "≥ 3 merged PRs",
    limited: "< 3 merged PRs",
    insufficient: "—",
  },
  {
    dimension: "Judgment",
    high: "≥ 5 merged PRs",
    limited: "3–4 merged PRs",
    insufficient: "< 3 (neutral 50th)",
  },
  {
    dimension: "Gravity",
    high: "active in ≥ 6 of ~13 weeks",
    limited: "< 6 weeks",
    insufficient: "—",
  },
  {
    dimension: "Review Capital",
    high: "≥ 5 reviews given",
    limited: "1–4 reviews",
    insufficient: "0 reviews",
  },
];

export function ConfidenceThresholdTable() {
  return (
    <div className="overflow-hidden rounded border border-zinc-800">
      <table className="w-full text-left text-[12px]">
        <thead className="bg-zinc-900 text-[10px] uppercase tracking-wider text-zinc-500">
          <tr>
            <th className="px-4 py-2 font-normal">Dimension</th>
            <th className="px-4 py-2 font-normal">High</th>
            <th className="px-4 py-2 font-normal">Limited</th>
            <th className="px-4 py-2 font-normal">Insufficient</th>
          </tr>
        </thead>
        <tbody className="font-mono text-[11px]">
          {CONFIDENCE_THRESHOLDS.map((row) => (
            <tr
              key={row.dimension}
              className="border-t border-zinc-800 text-zinc-300"
            >
              <td className="px-4 py-2 text-zinc-200">{row.dimension}</td>
              <td className="px-4 py-2">{row.high}</td>
              <td className="px-4 py-2">{row.limited}</td>
              <td className="px-4 py-2 text-zinc-500">{row.insufficient}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
