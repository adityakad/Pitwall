// Shapes returned by the PitWall API (see src/pitwall/answer/models.py and api.py).

import type { Ruling } from "./legal/types";

export type Role = "user" | "assistant";

export interface Turn {
  role: Role;
  content: string;
}

export interface Citation {
  article_id: string;
  chunk_id: string;
  entry_id: string;
  document: string;
  document_title: string;
  title: string | null;
  page: number;
  applies_from: number | null;
  applies_until?: number | null; // optional fields: absent in answers saved before Phase 2
  same_in?: number | null; // the later season whose rulebook repeats this rule word for word
  again_from?: number | null; // the season from which this text, now over, is the rule again
  quote: string;
  table_heading?: string[] | null; // set when the quote is a table row, "| cell | cell |"
}

export interface Usage {
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
}

/** An article the model was given, and its place in each search's list (bm25, vector, rrf). */
export interface ReadPassage {
  entry_id: string;
  article_id: string;
  title: string | null;
  document: string;
  applies_from: number | null;
  ranks: Record<string, number>;
  scores: Record<string, number>;
  added: string | null; // "related", "meaning", "other_year" or "section": not among the best results itself
}

export type RefusalReason = "no_relevant_text" | "not_supported" | "unverified_citations" | "deleted_rule";

/** A rule the FIA has crossed out. The PDF still shows it, so people ask about it. */
export interface DeletedRule {
  article_id: string; // the number it had
  title: string;
  text: string; // its opening paragraph
  document: string;
  issue: string;
  page: number;
  pdf_url: string | null;
  number_now: string | null; // title of the rule that has the number now
}

export interface AskResponse {
  question: string;
  answer: string;
  refused: boolean;
  refusal_reason: RefusalReason | null;
  deleted?: DeletedRule | null; // set when the question names one
  citations: Citation[];
  cited_article_ids: string[];
  read_entry_ids?: string[]; // what the model was given; absent in answers saved before Dec 2026
  read?: ReadPassage[]; // the same, with how each was found; absent before Phase 5
  search_terms?: string[]; // the rulebook's words searched for besides the question's own
  second_look?: string[] | null; // searched for because the first articles held no answer
  dropped_claims?: string[];
  dropped_quotes?: string[];
  retrieval_setup: string;
  usage: Usage | null;
  latency_ms: number | null;
  timings_ms: Record<string, number>;
  standalone_question: string | null;
  share?: string | null; // for a link to this answer; absent when the API can't sign one
  condense_usage: Usage | null;
  trace_id: string | null;
  cached: boolean;
  same_as?: string | null; // the question this answer was written for, if it is another wording
  prepared_on?: string | null; // YYYY-MM-DD: written ahead of time, for a suggested question
}

export interface Passage {
  entry_id: string;
  article_id: string;
  title: string | null;
  document: string;
  page: number;
  applies_from: number | null;
}

export type Stage = "condensing" | "retrieving" | "generating" | "searching_again" | "verifying";

// Events of POST /ask/stream and POST /verdicts/stream.
export type StreamEvent =
  | { event: "stage"; data: { stage: Stage } }
  | { event: "rewritten"; data: { question: string } }
  | { event: "sources"; data: { passages: Passage[] } }
  | { event: "answer"; data: AskResponse }
  | { event: "verdict"; data: Ruling }
  | { event: "error"; data: { status: number; detail: string } };
