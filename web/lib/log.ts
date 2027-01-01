// The rulebook log: every issue of the regulations that the FIA lists, and what it changed in the
// one before. Built by src/pitwall/rulelog.py into data/log.json (a line for each issue),
// data/log/ (its changes) and data/history.json (the issues that changed each rule of today).

import historyJson from "@/data/history.json";
import logJson from "@/data/log.json";
import atlasJson from "@/public/atlas.json";
import type { RawAtlas } from "./atlas";
import { type Words, entryHref } from "./regulations";
import { NEWEST } from "./season";
import { sectionName } from "./sections";

export type Kind = "amended" | "new" | "moved" | "removed";
export type Counts = Partial<Record<Kind, number>>;

export interface Issue extends Counts {
  slug: string; // "2026-sporting-09"
  season: number;
  document: string;
  number: number;
  date: string; // "2026-10-01"
  url: string;
  pages?: number;
  rules?: number;
  before?: string; // the issue it is compared with
  why?: "first" | "numbers"; // why it isn't compared with any
}

export interface Changed {
  kind: Kind;
  entry: string; // its id in that issue; in the one before, if it is gone
  before?: string;
  article: string;
  was?: string;
  title?: string;
  chapter: string;
  page: number;
  season?: number; // announced for that season
  words?: (Omit<Words, "change"> & Partial<Words>)[];
  more?: number; // edits left out
}

export const LOG = logJson as Issue[];
const bySlug = new Map(LOG.map((issue) => [issue.slug, issue]));
export const issueOf = (slug: string): Issue | undefined => bySlug.get(slug);

export const issueHref = (slug: string) => `/regulations/log/${slug}`;
const two = (n: number) => String(n).padStart(2, "0");

/** "Issue 09", as on the FIA's covers. */
export const issueNumber = ({ number }: Pick<Issue, "number">) => `Issue ${two(number)}`;
/** "2026 Sporting Regulations, Issue 09" */
export const issueName = (issue: Issue) => `${issue.season} ${sectionName(issue.document)}, ${issueNumber(issue)}`;

/** "1 October 2026" */
export const longDate = (date: string) =>
  new Date(`${date}T00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
/** "1 Oct" */
export const shortDate = (date: string) =>
  new Date(`${date}T00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).replace("Sept", "Sep");

/** How many rules have other words than before, or are new or gone. A new number alone isn't
 * counted. */
export const changedRules = ({ amended = 0, new: added = 0, removed = 0 }: Counts) => amended + added + removed;

/** "50 reworded, 8 new, 2 renumbered and 3 removed" */
export function tallyOf({ amended, new: added, moved, removed }: Counts): string {
  const parts = [
    amended && `${amended} reworded`,
    added && `${added} new`,
    moved && `${moved} only renumbered`,
    removed && `${removed} removed`,
  ].filter(Boolean);
  if (!parts.length) return "No rule says anything different";
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : String(parts[0]);
}

export interface Day {
  date: string;
  issues: Issue[];
  rules: number; // changed that day
}

/** The days the FIA published something, earliest first, each with its issues from A to F. */
export function daysOf(log: Issue[]): Day[] {
  const days = new Map<string, Issue[]>();
  for (const issue of log) days.set(issue.date, [...(days.get(issue.date) ?? []), issue]);
  return [...days]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([date, issues]) => ({ date, issues, rules: issues.reduce((sum, i) => sum + changedRules(i), 0) }));
}

/** The issues of the same rulebook before and after this one. */
export function neighbours(issue: Issue, log = LOG): { earlier?: Issue; later?: Issue } {
  const own = log
    .filter((i) => i.season === issue.season && i.document === issue.document)
    .sort((a, b) => a.number - b.number);
  const at = own.findIndex((i) => i.slug === issue.slug);
  return { earlier: own[at - 1] ?? (issue.before ? log.find((i) => i.slug === issue.before) : undefined), later: own[at + 1] };
}

/** What an issue changed. Nothing if it isn't compared with another. */
export async function changesOf(issue: Issue): Promise<Changed[]> {
  if (!issue.before) return [];
  return (await import(`../data/log/${issue.slug}.json`)).default as Changed[];
}

export interface Chapter {
  heading: string; // "ARTICLE B5: RACE"
  number: string; // "B5", "Appendix B1"
  changes: Changed[]; // new words, new rules, removed rules
  moved: Changed[]; // the same words under another number
}

const numberOf = (heading: string) => heading.split(":")[0].replace(/^article\s+/i, "").replace(/^APPENDIX/, "Appendix");

/** Articles before appendices, and B5.2 before B5.10. */
function inOrder(a: string, b: string): number {
  const [x, y] = [a, b].map((s) => s.startsWith("Appendix"));
  return Number(x) - Number(y) || a.localeCompare(b, "en", { numeric: true });
}

export function chaptersOf(changes: Changed[]): Chapter[] {
  const chapters = new Map<string, Chapter>();
  for (const change of changes) {
    const number = numberOf(change.chapter);
    const chapter = chapters.get(number) ?? { heading: change.chapter, number, changes: [], moved: [] };
    (change.kind === "moved" ? chapter.moved : chapter.changes).push(change);
    chapters.set(number, chapter);
  }
  const sorted = [...chapters.values()].sort((a, b) => inOrder(a.number, b.number));
  for (const { changes: own, moved } of sorted) {
    for (const list of [own, moved]) {
      list.sort((a, b) => inOrder(a.article, b.article) || a.entry.localeCompare(b.entry, "en", { numeric: true }));
    }
  }
  return sorted;
}

const pages = new Set((atlasJson as unknown as RawAtlas).entries.map(([id]) => id));

/** The page a rule of a season's rulebook has on this site, if it has one: the year stands in the
 * address when the rule reads differently that season. */
export function pageOf(entry: string, season: number): string | null {
  const [document, article, ...term] = entry.split(":");
  const dated = [document, article.includes("@") ? article : `${article}@${season}`, ...term].join(":");
  const id = [dated, entry].find((i) => pages.has(i));
  return id ? entryHref(id) : null;
}

/** Where to read what became of a rule of this issue: its number can have changed since, and the
 * rule can be gone. */
export async function whereabouts(issue: Issue, log = LOG, changes = changesOf): Promise<(entry: string) => string | null> {
  const later = log
    .filter((i) => i.season === issue.season && i.document === issue.document && i.number > issue.number)
    .sort((a, b) => a.number - b.number);
  const steps = (await Promise.all(later.map(changes))).map((found) => ({
    renamed: new Map(found.flatMap((c) => (c.before && c.kind !== "new" ? [[c.before, c.entry] as const] : []))),
    gone: new Set(found.filter((c) => c.kind === "removed").map((c) => c.entry)),
  }));
  return (entry) => {
    let id = entry;
    for (const { renamed, gone } of steps) {
      if (!renamed.has(id) && gone.has(id)) return null;
      id = renamed.get(id) ?? id;
    }
    return pageOf(id, issue.season);
  };
}

type Story = [slug: string, kind: Kind, entry?: string][]; // newest first; the entry if it was another
const stories = historyJson as unknown as Record<string, Record<string, Story>>;

export interface Told {
  issue: Issue;
  kind: Kind;
  href: string; // where the log shows what it did to the rule
}

/** The issues that changed a rule, newest first. `id`: as on this site. `season`: whose text. */
export function storyOf(id: string, season = NEWEST): Told[] {
  const own = stories[season] ?? {};
  const entry = own[id] ? id : id.replace(`@${season}`, "");
  return (own[entry] ?? []).map(([slug, kind, then]) => ({
    issue: bySlug.get(slug)!,
    kind,
    href: `${issueHref(slug)}#${anchorOf(then ?? entry)}`,
  }));
}

/** A rule's place on the page of an issue. */
export const anchorOf = (entry: string) => entry.slice(entry.indexOf(":") + 1).replace(/[^\w.@-]+/g, "-");
