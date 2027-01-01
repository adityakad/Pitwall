// The rulebook as data for the 3D scene: every entry with its size and its place on the map.
// public/atlas.json is built offline by src/pitwall/atlas.py and served as a static file, so it
// loads even while the free API host is waking up.

import size from "@/data/size.json";
import { type PartKey, partFor } from "./scene/parts";
import { SEASON } from "./season";

/** Lines in the current atlas, for text shown before it loads. */
export const RULE_LINES = size.lines;

export interface AtlasEntry {
  id: string; // "technical:C3.10.2", as in the API
  title: string;
  chapter: number;
  lines: number; // lines of text: one point each
  position: [number, number, number];
  part: PartKey | null;
  year: number | null; // for a text that isn't in force: the season it is of, or comes in
}

export interface Atlas {
  chapters: { document: string; heading: string }[];
  entries: AtlasEntry[];
  lines: number;
  parts: Map<PartKey, { rules: number; lines: number; first: string }>; // per part of the car, now
  index: Map<string, number>; // entry id -> position in `entries`
}

type RawEntry = [string, string, number, number, number, number, number, number?]; // the last: the year it was the rule
export interface RawAtlas {
  chapters: [string, string][];
  entries: RawEntry[];
}

export function parseAtlas(raw: RawAtlas, now = SEASON): Atlas {
  let lines = 0;
  const parts: Atlas["parts"] = new Map();
  const entries = raw.entries.map(([id, title, chapter, count, x, y, z, past]): AtlasEntry => {
    const part = partFor(id);
    const since = Number(/@(\d{4})/.exec(id)?.[1] ?? 0);
    const year = past ?? (since > now ? since : null);
    lines += count;
    if (part && year === null) {
      const seen = parts.get(part) ?? { rules: 0, lines: 0, first: id };
      parts.set(part, { ...seen, rules: seen.rules + 1, lines: seen.lines + count });
    }
    return { id, title, chapter, lines: count, position: [x, y, z], part, year };
  });
  return {
    chapters: raw.chapters.map(([document, heading]) => ({ document, heading })),
    entries,
    lines,
    parts,
    index: new Map(entries.map((e, i) => [e.id, i])),
  };
}

let loading: Promise<Atlas | null> | null = null;

/** The scene is an extra: without the file the app still works, so failures give null. */
export function loadAtlas(): Promise<Atlas | null> {
  loading ??= fetch("/atlas.json")
    .then((r) => (r.ok ? r.json() : null))
    .then((raw: RawAtlas | null) => (raw ? parseAtlas(raw) : null))
    .catch(() => null);
  return loading;
}

/** "sporting:B5.2.2@2028" -> { name: "B5.2.2", year: 2028 }; definitions go by their term. */
export function labelFor(entry: AtlasEntry): { name: string; year?: number; title?: string } {
  const [, article, definition] = entry.id.split(":");
  const year = entry.year ?? undefined;
  if (definition) return { name: entry.title, year };
  return { name: article.split("@")[0], year, title: entry.title };
}

export interface Region {
  name: string;
  centre: [number, number, number];
}

/** Chapters whose entries sit close together on the map, so their name says what is there. */
export function regions(atlas: Atlas, radius = 0.25, share = 0.75): Region[] {
  const found = atlas.chapters.flatMap(({ heading }, chapter) => {
    if (/: DEFINITIONS/.test(heading)) return []; // says nothing about the place
    const own = atlas.entries.filter((e) => e.chapter === chapter);
    if (own.length < 5) return [];
    const middle = (k: number) => own.map((e) => e.position[k]).sort((a, b) => a - b)[own.length >> 1];
    const centre: [number, number, number] = [middle(0), middle(1), middle(2)];
    const near = own.filter((e) => Math.hypot(...e.position.map((v, k) => v - centre[k])) < radius);
    return near.length >= own.length * share ? [{ name: chapterName(heading), centre }] : [];
  });
  // teams and engine makers have chapters of the same name, often in the same place
  return found.filter(
    ({ name, centre }, i) =>
      !found.slice(0, i).some((r) => r.name === name && Math.hypot(...r.centre.map((v, k) => v - centre[k])) < 2 * radius),
  );
}

/** "ARTICLE B4: LAP TIME CLASSIFIED SESSIONS (LTCS)" -> "Lap time classified sessions" */
export function chapterName(heading: string): string {
  const name = heading
    .replace(/^[^:]*:\s*/, "")
    .replace(/\s*\(.*?\)/g, "")
    .toLowerCase()
    .replace(/\b(?:fia|f1|pu|it)\b/g, (word) => word.toUpperCase())
    .replace(/\bsection [a-f]\b/g, (section) => section.slice(0, -1) + section.slice(-1).toUpperCase())
    .replace("formula one world championship", "Formula One World Championship");
  return name.charAt(0).toUpperCase() + name.slice(1);
}
