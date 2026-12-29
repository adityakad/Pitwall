// Shapes of "Was that legal?" (see src/pitwall/stewards/models.py).

import type { Citation, ReadPassage, Usage } from "../types";

export type Outcome = "against" | "allowed" | "depends" | "not_covered";
export type Session = "practice_or_qualifying" | "race_or_sprint";

export type PenaltyKind =
  | "five_seconds"
  | "ten_seconds"
  | "drive_through"
  | "stop_and_go"
  | "time_added"
  | "lap_deleted"
  | "grid_drop"
  | "back_of_grid"
  | "pit_lane_start"
  | "no_further_part"
  | "reprimand"
  | "disqualification"
  | "suspension"
  | "licence_points"
  | "fine"
  | "points_deduction"
  | "cost_cap_reduction"
  | "financial_penalty"
  | "sporting_penalty"
  | "further_penalty";

export interface Penalty {
  applies: string; // "in the race"
  kinds: PenaltyKind[];
  citation: Citation;
}

/** What the stewards choose from when the rule itself names no penalty. */
export interface GeneralPenalties {
  session: Session;
  penalties: { kind: PenaltyKind; text: string }[];
  citation: Citation;
}

export interface OpenFact {
  question: string;
  answers: string[]; // each can be added to the description as it is
}

/** What PitWall makes of an incident. Not a stewards' decision, whatever it is called here. */
export interface Ruling {
  incident: string;
  season: number;
  outcome: Outcome;
  reason: string;
  when: Session | "not_said" | "other";
  rules: Citation[];
  penalties: Penalty[];
  general: GeneralPenalties[];
  discretion: Citation | null; // that the stewards decide, and only if it is clear who is to blame
  open: OpenFact[];
  read: ReadPassage[];
  searches?: string[]; // what else was searched for, in the words a rulebook would use
  dropped_quotes: string[];
  usage: Usage | null;
  latency_ms: number | null;
  timings_ms: Record<string, number>;
  trace_id: string | null;
  cached: boolean;
  prepared_on: string | null; // YYYY-MM-DD: an example, judged ahead of time
  share: string | null;
}

export interface SharedRuling {
  verdict: Ruling;
  judged_on: string;
  outdated: boolean; // a quote is no longer in the regulations
}
