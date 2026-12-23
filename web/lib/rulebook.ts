// The whole rulebook at a glance: every rule by section and chapter, and what becomes of it next
// season. public/rulebook.json is built offline by src/pitwall/wall.py, so the page that shows it
// opens while the API sleeps.

import { chapterName } from "./atlas";
import { entryHref } from "./regulations";

export type Fate = "amended" | "new" | "moved" | "removed";

/** Id now, name, fate next season, id then: the last two are there if something happens to it. */
export type RawRule = [string, string, Fate?, string?];

export interface RawRulebook {
  sections: {
    key: string;
    letter: string;
    books: { season: number; issue: string; pdf: string | null }[];
    chapters: { id: string; heading: string; rules: RawRule[] }[];
  }[];
}

export type RawChapter = RawRulebook["sections"][number]["chapters"][number];

/** What a block on the wall stands for. The same words under another number are the same rule. */
export type State = "same" | "amended" | "new" | "removed";
export const stateOf = ([, , fate]: RawRule): State => (!fate || fate === "moved" ? "same" : fate);

export function countStates(chapters: RawChapter[]): Record<State, number> {
  const counts = { same: 0, amended: 0, new: 0, removed: 0 };
  for (const { rules } of chapters) for (const rule of rules) counts[stateOf(rule)] += 1;
  return counts;
}

/** "C3" -> "c3", "Appendix C1" -> "appendix-c1": its place on the contents page. */
export const chapterSlug = (id: string) => id.toLowerCase().replace(/\s+/g, "-");

/** The chapter's place on the contents page, open; an appendix in one piece opens itself. */
export function chapterHref(document: string, { id, rules }: RawChapter, seasons: number[]): string {
  const [now, , , then] = rules[0];
  if (rules.length === 1) return entryHref(now || then!);
  const slug = chapterSlug(id);
  const onlyThen = rules.every(([current]) => !current); // e.g. an article that is void today
  return `/regulations/${document}?${onlyThen ? `season=${seasons[1]}&` : ""}chapter=${slug}#${slug}`;
}

export interface RuleNote {
  number: string;
  name: string;
  note: string | null;
  href: string;
}

const numberOf = (id: string) => id.split(":")[1].split("@")[0];

/** What the wall says about one rule. */
export function noteFor([now, name, fate, then]: RawRule, next: number): RuleNote {
  const id = now || then!;
  const [number, later] = [numberOf(id), then ? numberOf(then) : null];
  const renumbered = later && later !== number ? later : null;
  const note = {
    amended: `Reworded in ${next}${renumbered ? `, as ${renumbered}` : ""}`,
    new: `New in ${next}`,
    moved: `Same words in ${next}${renumbered ? `, as ${renumbered}` : ""}`,
    removed: `Gone in ${next}`,
  };
  return {
    number: id.split(":").length > 2 ? "Definition" : number,
    name: name === name.toUpperCase() ? chapterName(name) : name,
    note: fate ? note[fate] : null,
    href: entryHref(id),
  };
}

let loading: Promise<RawRulebook | null> | null = null;

/** The names of the rules, for pointing at them. Without the file the wall is still a list of links. */
export function loadRulebook(): Promise<RawRulebook | null> {
  loading ??= fetch("/rulebook.json")
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  return loading;
}
