// Pictures without a canvas: the wordmark at the top of every page, where the lines rest while a
// page has nothing for them to draw, and the wall of rules, where every line has the block of its
// rule. The wall shows 2026 and 2027, so the lines that are new in 2028 stay dark there.

import type { Atlas } from "../atlas";
import { letters } from "../daily/letters";
import type { RawRulebook } from "../rulebook";
import { stateOf } from "../rulebook";
import { readColor } from "../scene/look";
import { FLOATS, type PointCloud, random, scattered } from "../scene/points";
import type { Rgb } from "../scene/renderer";
import { type Picture, SPOT } from "./picture";

// --- the wordmark ---------------------------------------------------------------------------------

export type Wordmark = (brand: HTMLElement) => Picture;

/** Samples the letters once; the picture then follows the size and colours of the header. */
export async function wordmark(count: number): Promise<Wordmark | null> {
  const drawn = await letters("PitWall", getComputedStyle(document.body).fontFamily, count);
  if (!drawn) return null;
  const order = scattered(count); // neighbours in the rules leave from all over the word
  return (brand) => {
    const { width, height } = brand.getBoundingClientRect();
    const second = brand.querySelector("span");
    const split = second ? second.offsetLeft - brand.offsetLeft : width;
    const style = getComputedStyle(brand);
    const [first, last] = [readColor(style, "--text"), readColor(style, "--accent")];
    const tall = width / drawn.aspect;
    const spots = new Float32Array(count * SPOT);
    for (let i = 0; i < count; i++) {
      const at = order[i] * 4;
      const x = width / 2 + drawn.points[at] * tall;
      spots.set([x, height / 2 - drawn.points[at + 1] * tall, 1.3, ...(x < split ? first : last), 0.3], i * SPOT);
    }
    return { spots, lines: true };
  };
}

// --- the wall of rules ----------------------------------------------------------------------------

/** Which block on the wall each entry of the map belongs to: chapter by chapter, as on the page.
 * A version for a season that isn't on the wall goes with the rule it comes from. */
export function blocksOf(atlas: Atlas, book: RawRulebook): Int32Array {
  const at = new Map<string, number>();
  let n = 0;
  for (const { chapters } of book.sections) {
    for (const { rules } of chapters) {
      for (const [now, , , then] of rules) {
        for (const id of [now, then]) if (id && !at.has(id)) at.set(id, n);
        n += 1;
      }
    }
  }
  return Int32Array.from(atlas.entries, ({ id }) => {
    const plain = id.split("@")[0];
    return at.get(id) ?? at.get(plain) ?? at.get(plain.split(":").slice(0, 2).join(":")) ?? -1;
  });
}

interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** The lines of every rule, side by side in its block, so that together they fill it. Blocks above
 * or below what is `seen` of the wall take their lines just outside, where they fly out of sight. */
export function onBlocks(cloud: PointCloud, blocks: Int32Array, boxes: Box[], colors: Rgb[], seen: { top: number; bottom: number }): Picture {
  const spots = new Float32Array(cloud.count * SPOT);
  const rand = random(5);
  const blockOf = (i: number) => blocks[cloud.data[i * FLOATS + 6]];
  const lines = new Uint16Array(boxes.length);
  for (let i = 0; i < cloud.count; i++) lines[blockOf(i)] += 1;
  const placed = new Uint16Array(boxes.length);
  for (let i = 0; i < cloud.count; i++) {
    const block = blockOf(i);
    const box = boxes[block];
    if (!box) continue; // no place on the wall: it stays dark
    const columns = Math.max(1, Math.round(Math.sqrt((lines[block] * box.width) / box.height)));
    const rows = Math.ceil(lines[block] / columns);
    const n = placed[block]++;
    const x = box.left + (((n % columns) + 0.5) / columns) * box.width;
    const y = box.top + ((Math.floor(n / columns) + 0.5) / rows) * box.height;
    const size = Math.min(9, 1.7 * Math.max(box.width / columns, box.height / rows));
    const inside = Math.min(seen.bottom + 20 + rand() * 200, Math.max(seen.top - 20 - rand() * 200, y));
    spots.set([x, inside, size, ...colors[block], 0.62], i * SPOT);
  }
  return { spots, lines: true };
}

export function wallPicture(wall: HTMLElement, cloud: PointCloud, blocks: Int32Array, book: RawRulebook): Picture {
  const frame = wall.getBoundingClientRect();
  const style = getComputedStyle(wall);
  const [text, paper, later, gone] = ["--text", "--bg", "--scene-later", "--accent"].map((name) => readColor(style, name));
  const block = text.map((v, k) => v * 0.22 + paper[k] * 0.78) as Rgb; // as in the styles
  const boxes = [...wall.querySelectorAll(".cells > i")].map((el) => {
    const { left, top, width, height } = el.getBoundingClientRect();
    return { left: left - frame.left, top: top - frame.top, width, height };
  });
  const colors = book.sections.flatMap((s) => s.chapters.flatMap((c) => c.rules.map((rule) => ({ same: block, amended: later, new: later, removed: gone })[stateOf(rule)])));
  return onBlocks(cloud, blocks, boxes, colors, { top: -frame.top, bottom: window.innerHeight - frame.top });
}
