// The eval results that ship with the page (built by `make eval-publish`): every question asked
// in the last full run, and the score of every run before it.

import data from "@/data/evals.json";

export type Outcome =
  | "right"
  | "refused"
  | "missed"
  | "other_article"
  | "doubtful"
  | "incomplete"
  | "invented"
  | "failed";
export type Count = [number, number]; // how many of how many

export interface Scores {
  found: Count | null;
  cited: Count | null;
  faithful: Count | null;
  complete?: Count | null; // states every fact it should: not checked in the first runs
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
  next_season?: Scores | null; // about the 2027 rulebook: not in the runs before it
  other_sections?: Scores | null; // about sections A, D, E and F: read since phase 8
}

export interface EvalQuestion {
  id: string;
  question: string;
  group: "rulebook" | "everyday" | "next_season" | "other_sections";
  in_scope: boolean;
  outcome: Outcome;
  expected: string[];
  cited: string[];
  place: number | null;
  answer: string | null;
  judge: string | null;
  left_out: string[]; // facts the answer should state and doesn't
}

export interface Evals {
  date: string;
  commit: string;
  model: string;
  judge: string;
  cost_usd: number;
  p50_ms: number;
  unreviewed: number; // questions whose expected answer no person has checked yet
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
  incomplete: "Left something out",
  invented: "Answered, but the rules don't say",
  failed: "Not counted: the model was overloaded",
};

export type Result = "good" | "bad" | "out";
export const result = (q: EvalQuestion): Result =>
  q.outcome === "failed" ? "out" : q.outcome === "right" || q.outcome === "refused" ? "good" : "bad";

export interface Group {
  key: EvalQuestion["group"] | "outside";
  name: string;
  questions: EvalQuestion[];
}

/** The questions in groups: by how they are worded, about 2027, and those the rules don't answer. */
export function groups(questions: EvalQuestion[]): Group[] {
  const inside = questions.filter((q) => q.in_scope);
  const all: Group[] = [
    { key: "rulebook", name: "Asked in the rulebook's words", questions: inside.filter((q) => q.group === "rulebook") },
    { key: "everyday", name: "Asked in everyday words", questions: inside.filter((q) => q.group === "everyday") },
    { key: "next_season", name: "About the 2027 rulebook", questions: inside.filter((q) => q.group === "next_season") },
    {
      key: "other_sections",
      name: "About points, money and the factory",
      questions: inside.filter((q) => q.group === "other_sections"),
    },
    { key: "outside", name: "Not in the rules, so it should refuse", questions: questions.filter((q) => !q.in_scope) },
  ];
  return all.filter((g) => g.questions.length > 0);
}

/** "B8.2.7@2027" is the rule of that number in the 2027 rulebook: "Art. B8.2.7 (2027)". */
export function articleNames(ids: string[]): string {
  return ids
    .map((id) => id.replace(/@(\d{4})$/, " ($1)"))
    .map((id) => (id.startsWith("Appendix") ? id : `Art. ${id}`))
    .join(", ");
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
