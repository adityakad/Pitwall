// The questions, one a day, in turn. Only for the server: the browser gets the day's own.

import data from "@/data/daily.json";
import atlas from "@/public/atlas.json";
import { type RawAtlas, labelFor, parseAtlas } from "@/lib/atlas";
import { daysBetween } from "./days";

export interface Question {
  id: string;
  question: string;
  choices: string[];
  right: number;
  word: string; // the answer in at most nine letters, for the points to spell
  entry: string; // the article that settles it
  quote: string; // its own words
  why: string;
}

export interface Article {
  id: string;
  name: string; // "Art. B1.6.3"
  title: string;
  year?: string; // when the text is a later season's
  lines: number;
}

export const FIRST: string = data.since;
export const QUESTIONS: Question[] = data.questions;

export const questionOf = (day: string): Question => QUESTIONS[daysBetween(FIRST, day) % QUESTIONS.length];

const { entries, index } = parseAtlas(atlas as unknown as RawAtlas);

export function articleOf({ entry }: Question): Article {
  const found = entries[index.get(entry)!];
  const { name, year } = labelFor(found);
  // appendices have their titles in capitals
  const title = /[a-z]/.test(found.title) ? found.title : found.title[0] + found.title.slice(1).toLowerCase();
  return { id: entry, name: name.startsWith("Appendix") ? name : `Art. ${name}`, title, year, lines: found.lines };
}
