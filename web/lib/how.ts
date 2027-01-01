// "How this was answered": what an answer's own data says about how it was made, step by step.

import type { AskResponse, ReadPassage } from "./types";

/** Older saved answers, and links that carry only the answer, don't say. */
export const tellsHow = (response: AskResponse): boolean => !!response.read?.length;

const ordinals = new Intl.PluralRules("en", { type: "ordinal" });
const SUFFIX: Record<string, string> = { one: "st", two: "nd", few: "rd", other: "th" };

/** 1 -> "1st", 22 -> "22nd" */
export const ordinal = (n: number): string => `${n}${SUFFIX[ordinals.select(n)]}`;

/** The searches an article's places are shown for. The API's names for them, and ours. */
export const SEARCHES = [
  { stage: "bm25", name: "Words", about: "Keyword search (BM25): the same words" },
  { stage: "vector", name: "Meaning", about: "Embedding search: similar meaning, whatever the words" },
  { stage: "rrf", name: "Both", about: "Both lists put together (reciprocal rank fusion)" },
  { stage: "rerank", name: "Reranked", about: "Scored again by a cross-encoder" },
];

export const searchesIn = (read: ReadPassage[]) =>
  SEARCHES.filter(({ stage }) => read.some((p) => stage in p.ranks));

/** 37.2 -> "37 ms", 1290 -> "1.3 s", 0.5 -> "under 1 ms" */
export function formatTime(ms: number): string {
  if (ms < 1) return "under 1 ms";
  return ms < 100 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(ms < 1000 ? 2 : 1)} s`;
}

export interface Step {
  key: "condense" | "retrieval" | "again" | "generation" | "verify";
  name: string;
  ms: number | null; // null when the answer was written ahead of time: nobody waited for it
}

/** The steps the answer went through, in order, with the time each took. */
export function steps(response: AskResponse): Step[] {
  const { refusal_reason: reason, timings_ms: times } = response;
  // a model that says the rules don't answer the question gives nothing to check
  const unchecked = reason === "not_supported" || (reason === "deleted_rule" && !("verify" in times));
  const names: [Step["key"], string][] = [
    ["condense", "Follow-up reworded"],
    ["retrieval", "Rules searched"],
    ["again", "Searched again"],
    ["generation", "Answer written"],
    ["verify", "Quotes checked"],
  ];
  return names
    .filter(
      ([key]) =>
        key === "retrieval" ||
        (key === "condense" && !!response.standalone_question) ||
        (key === "again" && lookedTwice(response)) ||
        (key === "generation" && !!response.usage) ||
        (key === "verify" && !!response.usage && !unchecked),
    )
    .map(([key, name]) => ({ key, name, ms: key === "again" ? again(times) : (times[key] ?? null) }));
}

/** The first articles held no answer, so it was searched again before answering or refusing. */
export const lookedTwice = (response: AskResponse): boolean => response.second_look != null;

const again = ({ wording, second_look }: Record<string, number>): number | null =>
  second_look == null ? null : second_look + (wording ?? 0);

const plural = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;

/** What the quote check found, in words. */
export function checkResult(response: AskResponse): string {
  const kept = response.citations.length;
  const dropped = response.dropped_quotes?.length ?? 0;
  const claims = response.dropped_claims?.length ?? 0;
  if (kept === 0) return "None of the model's quotes is in the regulations, so PitWall gives no answer.";
  const out = [
    kept === 1 ? "The quote is in the regulations, word for word." : `All ${kept} quotes are in the regulations, word for word.`,
  ];
  if (dropped) out.push(`${plural(dropped, "other quote")} ${dropped === 1 ? "wasn't, and was" : "weren't, and were"} left out.`);
  if (claims) out.push(`${plural(claims, "sentence")} about a later season had no rule behind ${claims === 1 ? "it" : "them"}, and ${claims === 1 ? "was" : "were"} taken out.`);
  return out.join(" ");
}
