// The page of changes: which of them to show, and under which chapter.

import { type ChangedEntry, documentShortName } from "./regulations";
import { PARTS, type PartKey, partFor } from "./scene/parts";

export interface Filter {
  season: number;
  document?: "sporting" | "technical";
  part?: PartKey;
}

const PATH = "/regulations/changes";
const OPEN_BELOW = 30; // chapters start open when they hold fewer changes than this in all

export const seasonsOf = (changes: ChangedEntry[]) => [...new Set(changes.map((c) => c.season.year))].sort();

type Query = Record<string, string | string[] | undefined>;

/** What the address asks for; anything unknown is left out. */
export function filterFrom(query: Query, seasons: number[]): Filter {
  const season = seasons.find((year) => String(year) === query.season) ?? seasons[0];
  const part = PARTS.find((p) => p.key === query.part)?.key;
  if (part) return { season, part };
  const document = query.in === "sporting" || query.in === "technical" ? query.in : undefined;
  return { season, document };
}

export function changesHref({ season, document, part }: Filter, seasons: number[]): string {
  const query = new URLSearchParams();
  if (season !== seasons[0]) query.set("season", String(season));
  if (part) query.set("part", part);
  else if (document) query.set("in", document);
  return query.size ? `${PATH}?${query}` : PATH;
}

export const matching = (changes: ChangedEntry[], { season, document, part }: Filter) =>
  changes.filter(
    ({ season: s, entry }) =>
      s.year === season && (!document || entry.document === document) && (!part || partFor(entry.id) === part),
  );

/** How many rules of a season change, for each part of the car. */
export function countByPart(changes: ChangedEntry[], season: number): Map<PartKey, number> {
  const counts = new Map<PartKey, number>();
  for (const { entry } of matching(changes, { season })) {
    const part = partFor(entry.id);
    if (part) counts.set(part, (counts.get(part) ?? 0) + 1);
  }
  return counts;
}

export interface ChangedChapter {
  document: string;
  heading: string;
  open: boolean;
  count: number;
  changes: ChangedEntry[]; // new words, new rules, removed rules
  moved: ChangedEntry[]; // the same words under another number
}

/** `open`: start with every chapter open, also when there are many changes. */
export function byChapter(changes: ChangedEntry[], open = false): ChangedChapter[] {
  const chapters = new Map<string, ChangedChapter>();
  for (const change of changes) {
    const { document } = change.entry;
    const key = `${document}:${change.chapter}`;
    const chapter = chapters.get(key) ?? {
      ...{ document, heading: change.chapter, open: open || changes.length < OPEN_BELOW },
      ...{ count: 0, changes: [], moved: [] },
    };
    (change.season.kind === "moved" ? chapter.moved : chapter.changes).push(change);
    chapter.count += 1;
    chapters.set(key, chapter);
  }
  return [...chapters.values()];
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** "20 reworded, 3 new, 4 renumbered and 2 removed" */
export function tally(changes: ChangedEntry[]): string {
  const count = (kind: string) => changes.filter((c) => c.season.kind === kind).length;
  const parts = [
    count("amended") && `${count("amended")} reworded`,
    count("new") && `${count("new")} new`,
    count("restored") && plural(count("restored"), "going back to an earlier text", "going back to earlier texts"),
    count("moved") && `${count("moved")} renumbered`,
    count("removed") && `${count("removed")} removed`,
  ].filter(Boolean);
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : String(parts[0] ?? "");
}

/** What the list below is about: "the front wing", "the Sporting Regulations". */
export function scopeOf({ document, part }: Filter): string | null {
  if (part) return PARTS.find((p) => p.key === part)!.label;
  return document ? `${documentShortName(document)} Regulations` : null;
}
