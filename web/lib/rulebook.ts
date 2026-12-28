// The whole rulebook at a glance: every rule by section and chapter, in two seasons, and what
// becomes of it from the first to the second. public/rulebook.json is built offline by src/pitwall/wall.py, so the page that shows it
// opens while the API sleeps.

import { chapterName } from "./atlas";
import { entryHref } from "./regulations";
import { SEASON } from "./season";

export type Fate = "amended" | "new" | "moved" | "removed";

/** Id in the first season, name, fate in the second, id then: the last two are there if something
 * happens to it. */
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
export function chapterHref(document: string, { id, rules }: RawChapter, seasons: number[], now = SEASON): string {
  if (rules.length === 1) return entryHref(idsOf(rules[0], now >= seasons[1]).shown);
  const slug = chapterSlug(id);
  // an article can be void in one of the seasons: then the other one's contents have it
  const at = now >= seasons[1] ? 1 : 0;
  const elsewhere = rules.every((rule) => !inBoth(rule)[at]);
  return `/regulations/${document}?${elsewhere ? `season=${seasons[1 - at]}&` : ""}chapter=${slug}#${slug}`;
}

/** The rule's id in the first season and in the second; none where it isn't a rule. */
const inBoth = ([first, , fate, then]: RawRule): [string | undefined, string | undefined] => [
  first || undefined,
  then ?? (fate === "removed" ? undefined : first),
];

/** The id to open, which is the rule in force if there is one, and the one it has in the other season. */
function idsOf(rule: RawRule, begun: boolean): { shown: string; other?: string } {
  const [first, second] = inBoth(rule);
  const [shown, other] = begun ? [second, first] : [first, second];
  return shown ? { shown, other } : { shown: other! };
}

export interface RuleNote {
  number: string;
  name: string;
  note: string | null;
  href: string;
}

const numberOf = (id: string) => id.split(":")[1].split("@")[0];

/** What the wall says about one rule. `next`: the second of its seasons. */
export function noteFor(rule: RawRule, next: number, now = SEASON): RuleNote {
  const [, name, fate] = rule;
  const begun = now >= next;
  const { shown: id, other } = idsOf(rule, begun);
  const number = numberOf(id);
  const renumbered = other && numberOf(other) !== number ? `, ${begun ? "was" : "as"} ${numberOf(other)}` : "";
  const note = {
    amended: `Reworded in ${next}${renumbered}`,
    new: `New in ${next}`,
    moved: `Same words in ${next}${renumbered}`,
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
