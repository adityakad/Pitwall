// Answers to the questions the page suggests, written ahead of time by the same pipeline as live
// ones (src/pitwall/prepared.py). They ship with the app, so they appear at once, also while the
// free API host sleeps, and cost none of the day's Gemini quota.

import suggested from "@/data/suggested.json";
import type { SharedAnswer } from "./shared";
import type { AskResponse } from "./types";

export const EXAMPLES: { slug: string; question: string; note?: string }[] = suggested.examples;

const PART_QUESTIONS = new Map(suggested.parts.map((s) => [s.slug, s.question]));

/** The question the scene offers about a part of the car. */
export const questionAbout = (part: string): string => PART_QUESTIONS.get(part) ?? "";

/** The same question, however it is typed. The API's cache does the same (limits.py). */
const key = (question: string) =>
  question.toLowerCase().replace(/[‘’]/g, "'").replace(/\s+/g, " ").trim().replace(/[ ?.!]+$/, "");

const SLUGS = new Map([...suggested.examples, ...suggested.parts].map((s) => [key(s.question), s.slug]));

let loading: Promise<Map<string, AskResponse>> | null = null;

/** Its own file, fetched when the page is up. If it can't be had, the API answers instead. */
export function loadPrepared(): Promise<Map<string, AskResponse>> {
  loading ??= import("@/data/answers.json")
    .then((file) => {
      const answers = file.default as unknown as { slug: string; response: AskResponse }[];
      // its link needs no signature: the answer is part of the site
      return new Map(answers.map((a) => [a.slug, { ...a.response, share: a.slug }]));
    })
    .catch(() => {
      loading = null;
      return new Map();
    });
  return loading;
}

export async function preparedAnswer(question: string): Promise<AskResponse | null> {
  const slug = SLUGS.get(key(question));
  return (slug && (await loadPrepared()).get(slug)) || null;
}

/** A prepared answer opened by its address, /answer/{slug}. */
export async function preparedShare(slug: string): Promise<SharedAnswer | null> {
  const response = (await loadPrepared()).get(slug);
  if (!response?.prepared_on) return null;
  const { question, answer, refused, refusal_reason, citations, prepared_on } = response;
  const { read, search_terms, dropped_claims, dropped_quotes, usage } = response;
  return {
    question, answer, refused, refusal_reason, citations, answered_on: prepared_on, outdated: false,
    how: { read, search_terms, dropped_claims, dropped_quotes, usage },
  };
}
