// The rulebook as data for the 3D scene: every entry with its size and its place on the map.
// public/atlas.json is built offline by src/pitwall/atlas.py and served as a static file, so it
// loads even while the free API host is waking up.

import { type PartKey, partFor } from "./scene/parts";

/** Lines in the current atlas, for text shown before it loads (a test keeps it in step). */
export const RULE_LINES = 25_538;

export interface AtlasEntry {
  id: string; // "technical:C3.10.2", as in the API
  title: string;
  chapter: number;
  lines: number; // lines of text: one point each
  position: [number, number, number];
  part: PartKey | null;
}

export interface Atlas {
  chapters: { document: string; heading: string }[];
  entries: AtlasEntry[];
  lines: number;
  parts: Map<PartKey, { rules: number; lines: number; first: string }>; // per part of the car, now
  index: Map<string, number>; // entry id -> position in `entries`
}

type RawEntry = [string, string, number, number, number, number, number];
export interface RawAtlas {
  chapters: [string, string][];
  entries: RawEntry[];
}

export function parseAtlas(raw: RawAtlas): Atlas {
  let lines = 0;
  const parts: Atlas["parts"] = new Map();
  const entries = raw.entries.map(([id, title, chapter, count, x, y, z]): AtlasEntry => {
    const part = partFor(id);
    lines += count;
    if (part && !id.includes("@")) {
      const seen = parts.get(part) ?? { rules: 0, lines: 0, first: id };
      parts.set(part, { ...seen, rules: seen.rules + 1, lines: seen.lines + count });
    }
    return { id, title, chapter, lines: count, position: [x, y, z], part };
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

/** "sporting:B5.2.2@2027" -> { name: "B5.2.2", year: "2027" }; definitions go by their term. */
export function labelFor(entry: AtlasEntry): { name: string; year?: string; title?: string } {
  const [, article, definition] = entry.id.split(":");
  if (definition) return { name: entry.title, year: article.split("@")[1] };
  const [name, year] = article.split("@");
  return { name, year, title: entry.title };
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
    .replace("formula one world championship", "Formula One World Championship");
  return name.charAt(0).toUpperCase() + name.slice(1);
}
