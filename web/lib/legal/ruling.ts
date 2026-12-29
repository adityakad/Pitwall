// "Was that legal?": what a ruling is called, what the light panel shows of it, and how one is
// opened from a link.

import examples from "@/data/incidents.json";
import { API_URL, ApiError } from "../api";
import type { AskResponse } from "../types";
import { type Board, type Flag, LINE, lettering } from "./matrix";
import type { Outcome, PenaltyKind, Ruling, Session, SharedRuling } from "./types";

export const PATH = "/was-that-legal";
export const MIN_CHARS = 10; // as in src/pitwall/stewards/models.py
export const MAX_CHARS = 600;

export const TITLES: Record<Outcome, string> = {
  allowed: "Legal",
  against: "Not legal",
  depends: "It depends",
  not_covered: "Not in these rules",
};
export const FLAGS: Record<Outcome, Flag> = { allowed: "green", against: "red", depends: "yellow", not_covered: "blue" };
export const SESSIONS: Record<Session, string> = {
  practice_or_qualifying: "In practice or qualifying",
  race_or_sprint: "In the race or sprint",
};

/** From the lightest to the heaviest: the order of the general lists too. */
export const PENALTIES: Record<PenaltyKind, string> = {
  reprimand: "Reprimand",
  lap_deleted: "Lap time deleted",
  five_seconds: "5 seconds",
  ten_seconds: "10 seconds",
  time_added: "Time added",
  drive_through: "Drive-through",
  stop_and_go: "Stop-and-go",
  grid_drop: "Grid drop",
  back_of_grid: "Back of the grid",
  pit_lane_start: "Pit lane start",
  licence_points: "Licence points",
  no_further_part: "Out of the session",
  fine: "Fine",
  financial_penalty: "Financial penalty",
  sporting_penalty: "Sporting penalty",
  further_penalty: "Further penalty",
  points_deduction: "Points taken away",
  cost_cap_reduction: "Lower cost cap",
  disqualification: "Disqualified",
  suspension: "Race ban",
};
const ORDER = Object.keys(PENALTIES) as PenaltyKind[];

/** Each kind once, from the lightest to the heaviest. */
export const inOrder = (kinds: PenaltyKind[]): PenaltyKind[] =>
  [...new Set(kinds)].sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));

/** What fits under the word on the panel: the penalties, or who decides. */
function footnote(ruling: Ruling): string | null {
  if (ruling.outcome !== "against") return null;
  const names = inOrder(ruling.penalties.flatMap((p) => p.kinds)).map((k) => PENALTIES[k]);
  if (!names.length) return ruling.discretion || ruling.general.length ? "The stewards decide" : null;
  const all = names.join(" · ");
  if (all.length <= LINE) return all;
  const short = `${names[0]} or more`;
  return short.length <= LINE ? short : names[0];
}

export const IDLE: Board = { flag: "chequered", lines: [{ text: "Was that", size: 2 }, { text: "legal?", size: 2 }] };
export const NOTED: Board = { flag: "none", lines: [{ text: "Noted", size: 3 }] };
export const INVESTIGATED: Board = { flag: "yellow", lines: [{ text: "Under", size: 2 }, { text: "investigation", size: 2 }] };
export const NO_SIGNAL: Board = { flag: "none", lines: [{ text: "No signal", size: 2 }] };

/** What is being written, as race control would send it. */
export function dictated(text: string): Board {
  const lines: string[] = [];
  let line = "";
  for (const word of lettering(text).split(/\s+/)) {
    const next = line ? `${line} ${word}` : word;
    if (next.length < LINE) line = next;
    else {
      lines.push(line);
      line = word.slice(0, LINE - 1);
    }
  }
  return { flag: "none", align: "left", lines: [...lines, `${line}_`].filter(Boolean).slice(-8).map((l) => ({ text: l, size: 1 })) };
}

export function boardOf(ruling: Ruling): Board {
  const flag = FLAGS[ruling.outcome];
  if (ruling.outcome === "not_covered") return { flag, lines: [{ text: "Not in", size: 2 }, { text: "these rules", size: 2 }] };
  const word = ruling.outcome === "depends" ? "Depends" : TITLES[ruling.outcome];
  const small = footnote(ruling);
  return { flag, lines: [{ text: word, size: 3 }, ...(small ? [{ text: small, size: 1 as const }] : [])] };
}

/** What a screen reader says when a ruling arrives. */
export const spokenRuling = ({ outcome, reason }: Ruling) => `${TITLES[outcome]}. ${reason}`;

/** The description with one more fact in it, or null if it gets too long. */
export function withFact(incident: string, fact: string): string | null {
  const told = `${/[.!?]$/.test(incident) ? incident : `${incident}.`} ${fact}`;
  return told.length <= MAX_CHARS ? told : null;
}

/** The shape that "How this was answered" reads. */
export function asResponse(ruling: Ruling): AskResponse {
  const citations = [...ruling.rules, ...ruling.penalties.map((p) => p.citation)];
  const times = ruling.timings_ms;
  return {
    question: ruling.incident,
    answer: ruling.reason,
    refused: ruling.outcome === "not_covered",
    refusal_reason: ruling.outcome === "not_covered" && !citations.length ? "not_supported" : null,
    citations,
    cited_article_ids: [...new Set(citations.map((c) => c.article_id))],
    read: ruling.read,
    dropped_quotes: ruling.dropped_quotes,
    retrieval_setup: "",
    usage: ruling.usage,
    latency_ms: ruling.latency_ms,
    search_terms: ruling.searches,
    timings_ms: { ...times, ...("wording" in times && { retrieval: (times.retrieval ?? 0) + times.wording }) },
    standalone_question: null,
    condense_usage: null,
    trace_id: ruling.trace_id,
    cached: ruling.cached,
    prepared_on: ruling.prepared_on,
  };
}

/* --- examples, and rulings opened from a link ------------------------------------------- */

export interface Example {
  slug: string;
  label: string;
  incident: string;
  outcome: Outcome;
}

export const EXAMPLES = examples as Example[];

/** Judged ahead of time (src/pitwall/stewards/prepared.py), so they are there at once, also while
 * the free API host sleeps. */
async function prepared(slug: string): Promise<SharedRuling | null> {
  const file = await import("@/data/verdicts.json");
  const saved = (file.default as unknown as { slug: string; verdict: Ruling }[]).find((v) => v.slug === slug);
  if (!saved?.verdict.prepared_on) return null;
  return { verdict: { ...saved.verdict, share: slug }, judged_on: saved.verdict.prepared_on, outdated: false };
}

/** A signed link has a full stop in it, "text.signature": only the API can tell that nobody
 * changed it. null when PitWall didn't make this link. */
export async function openRuling(token: string): Promise<SharedRuling | null> {
  if (!token.includes(".")) return prepared(token);
  const response = await fetch(`${API_URL}/verdicts/${encodeURIComponent(token)}`, { next: { revalidate: 3600 } });
  if (response.status === 404 || response.status === 422) return null;
  if (!response.ok) throw new ApiError(response.status, `The API answered ${response.status}.`);
  const shared = (await response.json()) as SharedRuling;
  return { ...shared, verdict: { ...shared.verdict, share: token } };
}

/* --- the last ones, kept in this tab: "back" from an article leads to the ruling again ----- */

const STORAGE_KEY = "pitwall:rulings:v1";
const KEPT = 10;

export interface Kept {
  id: string;
  ruling: Ruling;
  rating?: "right" | "wrong"; // what the visitor said of it
}

export function keptRulings(): Kept[] {
  try {
    const kept = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "[]");
    return Array.isArray(kept) ? kept : [];
  } catch {
    return []; // blocked or broken storage
  }
}

export function keep(one: Kept): void {
  try {
    const others = keptRulings().filter((k) => k.id !== one.id);
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify([one, ...others].slice(0, KEPT)));
  } catch {
    // it is still on the page
  }
}
