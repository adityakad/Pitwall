// How the judge that marks PitWall's answers did on mistakes planted for it (built by
// `make eval-judge`), and a few of those answers for visitors to judge themselves.

import data from "@/data/judge.json";
import { reflow } from "./regulationText";

interface Rule {
  article: string;
  title: string; // empty if the article has no heading of its own
  from: number | null; // the season it starts, or the one it was in force in; null: in force now
  paragraphs: string[];
}

export interface Round {
  id: string;
  question: string;
  rules: Rule[];
  answer: string;
  planted?: [number, number]; // where the mistake stands in the answer
  was?: string; // what stood there; empty if it was added
  caught?: boolean; // by the judge
}

interface Results {
  date: string;
  judge: string;
  kinds: { kind: string; caught: number; of: number }[];
  rounds: (Omit<Round, "rules"> & {
    rules: { article: string; title: string | null; from: number | null; text: string }[];
  })[];
}

const results = data as unknown as Results;

const NAMES: Record<string, string> = {
  number: "A number changed",
  opposite: "A rule turned around",
  extra: "A claim made up",
  later: "A change for 2028 made up",
  missing: "A fact taken out",
};

export const judge = results.judge;
export const kinds = results.kinds.map((k) => ({ ...k, name: NAMES[k.kind] ?? k.kind }));
export const caught = kinds.reduce((n, k) => n + k.caught, 0);
export const planted = kinds.reduce((n, k) => n + k.of, 0);

/** "C4.1 Minimum mass\nDuring the…": the number and the heading are shown apart from the text. */
export function split(article: string, title: string, from: number | null, text: string): Rule {
  const rest = text.startsWith(`${article} `) ? text.slice(article.length + 1) : text;
  const headed = title !== "" && rest.startsWith(`${title}\n`);
  return {
    article,
    from,
    title: headed ? title : "",
    paragraphs: reflow(headed ? rest.slice(title.length) : rest),
  };
}

export const rounds: Round[] = results.rounds.map((r) => ({
  ...r,
  rules: r.rules.map((rule) => split(rule.article, rule.title ?? "", rule.from, rule.text)),
}));

/** Both judge an untouched answer right by saying that it is backed, and a planted one by not. */
export const isRight = (round: Round, saysBacked: boolean) => saysBacked === !round.planted;
export const judgeIsRight = (round: Round) => round.caught ?? true;
