import { describe, expect, it } from "vitest";
import rulebook from "@/public/rulebook.json";
import { LOG, daysOf } from "./log";
import { heat, layoutOf, pack, rulesNow, unpack } from "./replay";
import type { RawRulebook } from "./rulebook";
import { tracksOf } from "./tracks";

const { sections } = rulebook as unknown as RawRulebook;
const days = daysOf(LOG);

describe("the days a rule changed on", () => {
  const tracks = sections.map((s) => tracksOf(s, days));
  it("are known for every rule of today", () => {
    sections.forEach((s, i) => expect(tracks[i].length).toBe(rulesNow(s).length));
    for (const { from, on } of tracks.flat()) {
      expect(from).toBeGreaterThanOrEqual(0);
      expect(on.every((d) => d >= from && d < days.length)).toBe(true);
    }
  });
  it("fit in a character each, and come back the same", () => {
    expect(days.length).toBeLessThanOrEqual(36);
    for (const own of tracks) expect(unpack(pack(own))).toEqual(own);
  });
});

it("lights a rule up on the day it changes, and lets it cool down", () => {
  const rule = { from: 0, on: [2, 5] };
  expect(heat(rule, 1)).toBe(0);
  expect(heat(rule, 2)).toBe(1);
  expect(heat(rule, 4)).toBeLessThan(heat(rule, 3));
  expect(heat(rule, 5)).toBe(1);
});

describe("the blocks", () => {
  const counts = sections.map((s) => rulesNow(s).length);
  it.each([288, 358, 700, 1200])("fit next to each other in %i pixels", (width) => {
    const { cells, size, slabs, height } = layoutOf(counts, width);
    expect(cells.length).toBe(counts.reduce((a, b) => a + b));
    expect(Math.max(...cells.map((c) => c.x)) + size).toBeLessThanOrEqual(width + 0.01);
    expect(Math.max(...cells.map((c) => c.y)) + size).toBeLessThanOrEqual(height + 0.01);
    expect(size).toBeGreaterThan(5);
    slabs.slice(1).forEach((slab, i) => expect(slab.x).toBeGreaterThan(slabs[i].x + slabs[i].width));
    expect(new Set(cells.map((c) => `${c.x.toFixed(2)} ${c.y.toFixed(2)}`)).size).toBe(cells.length);
  });
});
