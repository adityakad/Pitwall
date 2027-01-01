// The picture on the page of the log: every rule of today, and the days it was written or reworded.
// Without the data itself (lib/tracks): this part runs in the browser.

import type { RawRule, RawRulebook } from "./rulebook";

/** The rules of the newest season, in the order of the rulebook. */
export const rulesNow = (section: RawRulebook["sections"][number]): RawRule[] =>
  section.chapters.flatMap((c) => c.rules.filter(([, , fate]) => fate !== "removed"));
export const idNow = ([first, , , then]: RawRule): string => then ?? first;

export interface Track {
  from: number; // the day it is there from
  on: number[]; // the days its words changed, earliest first
}

/** A character for the day a rule is from, then one for each day it changed. Good for 36 days. */
export const pack = (tracks: Track[]) => tracks.map(({ from, on }) => [from, ...on].map((d) => d.toString(36)).join("")).join(" ");
export const unpack = (text: string): Track[] =>
  text.split(" ").map((rule) => {
    const [from, ...on] = [...rule].map((c) => parseInt(c, 36));
    return { from, on };
  });
/** How hot a rule is on a day: 1 on the day it changes, then cooling with every day after it. */
export function heat({ on }: Track, day: number): number {
  const last = on.findLast((d) => d <= day);
  return last === undefined ? 0 : 0.6 ** (day - last);
}

export interface Cell {
  x: number;
  y: number;
}
export interface Layout {
  size: number; // of a cell with the gap after it
  height: number;
  slabs: { x: number; width: number }[]; // one for each section
  cells: Cell[]; // of all sections, one after the other
}

/** Each section a slab, its rules in columns from top to bottom. As many rows as it takes for all of
 * them to fit side by side with cells of a good size. */
export function layoutOf(counts: number[], width: number, top = 0): Layout {
  const gap = width < 600 ? 7 : 20;
  const wanted = width < 600 ? 7 : 11;
  const room = width - gap * (counts.length - 1);
  const total = counts.reduce((a, b) => a + b, 0);
  let rows = Math.max(8, Math.floor((total * wanted) / room));
  const columns = () => counts.reduce((sum, n) => sum + Math.ceil(n / rows), 0);
  while (columns() * wanted > room && rows < total) rows += 1;
  const size = room / columns();
  const cells: Cell[] = [];
  const slabs: Layout["slabs"] = [];
  let x = 0;
  for (const count of counts) {
    for (let i = 0; i < count; i++) cells.push({ x: x + Math.floor(i / rows) * size, y: top + (i % rows) * size });
    const own = Math.ceil(count / rows) * size;
    slabs.push({ x, width: own });
    x += own + gap;
  }
  return { size, height: top + rows * size, slabs, cells };
}
