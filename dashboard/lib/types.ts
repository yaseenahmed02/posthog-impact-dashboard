/**
 * TypeScript contract for data.json. Mirrors pipeline/schemas/data_schema.json.
 * This is the source of truth for dashboard components — all 3 agents import from here.
 */

export type DimensionName =
  | "leverage"
  | "blast"
  | "judgment"
  | "gravity"
  | "review_capital";

export type Quadrant =
  | "quiet_multiplier"
  | "force_multiplier"
  | "heads_down_shipper"
  | "noise";

export type Confidence = "high" | "limited" | "insufficient";

export interface Exemplar {
  kind: string;
  label: string;
  url: string | null;
  numbers: Record<string, number>;
}

export interface DimensionScore {
  raw_score: number;
  percentile: number;
  confidence: Confidence;
  confidence_reason: string;
  signals: Record<string, number>;
  exemplars: Exemplar[];
}

export interface Totals {
  merged_prs: number;
  reviews_given: number;
  total_loc: number;
  directories_touched?: number;
  active_weeks?: number;
}

export interface Engineer {
  login: string;
  avatar_url: string;
  profile_url?: string;
  composite_percentile: number;
  composite_confidence_note: string | null;
  thesis: string;
  scores: Record<DimensionName, DimensionScore>;
  output_volume: number;
  totals: Totals;
  identification_source: "org_member" | "activity_heuristic";
  quadrant: Quadrant;
}

export interface ScatterPoint {
  login: string;
  x: number;
  y: number;
  quadrant: Quadrant;
  in_top5?: boolean;
}

export interface DimensionMeta {
  name: DimensionName;
  label: string;
  one_liner: string;
  formula_string: string;
  formula_latex: string;
  signal_descriptions: Record<string, string>;
}

export interface WhatsMissing {
  title: string;
  body: string;
}

export interface V2Signal {
  name: string;
  reason: string;
}

export interface Methodology {
  summary: string;
  glossary: {
    quadrants: Record<Quadrant, string>;
    theses: Record<string, string>;
  };
  whats_missing: WhatsMissing[];
  v2_signals: V2Signal[];
}

export interface Identification {
  org_member_count: number;
  heuristic_added_count: number;
  bots_excluded: string[];
  suspected_automation?: Record<string, string>;
}

export interface Meta {
  repo: string;
  window_start: string;
  window_end: string;
  window_days: number;
  co_change_window_days?: number;
  generated_at: string;
  engineer_count: number;
  identification: Identification;
}

export interface ImpactData {
  meta: Meta;
  engineers: Engineer[];
  top5: string[];
  scatter: ScatterPoint[];
  dimensions: Record<DimensionName, DimensionMeta>;
  methodology: Methodology;
}

export const DIMENSION_ORDER: readonly DimensionName[] = [
  "leverage",
  "blast",
  "judgment",
  "gravity",
  "review_capital",
] as const;

export const DIMENSION_LABELS: Record<DimensionName, string> = {
  leverage: "Leverage",
  blast: "Blast Radius",
  judgment: "Judgment",
  gravity: "Gravity",
  review_capital: "Review Capital",
};

export const QUADRANT_LABELS: Record<Quadrant, string> = {
  quiet_multiplier: "Quiet Multiplier",
  force_multiplier: "Force Multiplier",
  heads_down_shipper: "Heads-Down Shipper",
  noise: "Under-Indexed",
};
