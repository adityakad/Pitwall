// The eval results that ship with the page (built by `make eval-publish`): every question asked
// in the last full run, and the score of every run before it.

import data from "@/data/evals.json";

export type Outcome = "right" | "refused" | "missed" | "other_article" | "doubtful" | "invented" | "failed";
export type Count = [number, number]; // how many of how many

export interface Scores {
  found: Count | null;
  cited: Count | null;
  faithful: Count | null;
  refused: Count | null;
  false_changes: number | null;
}

export interface Run {
  date: string;
  commit: string;
  name: string;
  changed: string;
  rulebook: Scores | null;
  everyday: Scores | null;
}

export interface EvalQuestion {
  id: string;
  question: string;
  group: "rulebook" | "everyday";
  in_scope: boolean;
  outcome: Outcome;
  expected: string[];
  cited: string[];
  place: number | null;
  answer: string | null;
  judge: string | null;
}

export interface Evals {
  date: string;
  commit: string;
  model: string;
  judge: string;
  cost_usd: number;
  p50_ms: number;
  runs: Run[];
  questions: EvalQuestion[];
}

export const evals = data as unknown as Evals;

/** What happened, in a word or two. */
export const OUTCOMES: Record<Outcome, string> = {
  right: "Right",
  refused: "Rightly refused",
  missed: "Refused, but the rules say",
  other_article: "Cited another article",
  doubtful: "Not fully backed by its quotes",
  invented: "Answered, but the rules don't say",
  failed: "Not counted: the model was overloaded",
};

export type Result = "good" | "bad" | "out";
export const result = (q: EvalQuestion): Result =>
  q.outcome === "failed" ? "out" : q.outcome === "right" || q.outcome === "refused" ? "good" : "bad";

export interface Group {
  key: "rulebook" | "everyday" | "outside";
  name: string;
  questions: EvalQuestion[];
}

/** The questions in three groups, by how they are worded and whether the rules answer them. */
export function groups(questions: EvalQuestion[]): Group[] {
  const inside = questions.filter((q) => q.in_scope);
  return [
    { key: "rulebook", name: "Asked in the rulebook's words", questions: inside.filter((q) => q.group === "rulebook") },
    { key: "everyday", name: "Asked in everyday words", questions: inside.filter((q) => q.group === "everyday") },
    { key: "outside", name: "Not in the rules, so it should refuse", questions: questions.filter((q) => !q.in_scope) },
  ];
}

/** [right, counted]: questions the model wasn't there for don't count either way. */
export function tally(questions: EvalQuestion[]): Count {
  return [
    questions.filter((q) => result(q) === "good").length,
    questions.filter((q) => result(q) !== "out").length,
  ];
}

export const percent = ([n, of]: Count): string => `${Math.round((100 * n) / of)}%`;

/** For each run, whether its share is the best up to then: a timing screen's purple. */
export function bests(counts: (Count | null)[]): boolean[] {
  let best = -1;
  return counts.map((count) => {
    if (!count) return false;
    const share = count[0] / count[1];
    if (share <= best) return false;
    best = share;
    return true;
  });
}
