import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { parseAtlas } from "../atlas";
import { type RawRulebook } from "../rulebook";
import { Engine } from "../scene/engine";
import { FLOATS, pointsOf } from "../scene/points";
import { projectPoint, viewMatrix } from "../scene/renderer";
import { type Picture, SPOT, pair, spotsFrom, wind } from "./picture";
import { blocksOf, onBlocks } from "./places";

const atlas = parseAtlas(JSON.parse(readFileSync("public/atlas.json", "utf8")));
const book = JSON.parse(readFileSync("public/rulebook.json", "utf8")) as RawRulebook;

/** [x, y, light] per spot. */
const spots = (...list: [number, number, number][]) => new Float32Array(list.flatMap(([x, y, light]) => [x, y, 2, 1, 1, 1, light]));
const at = (list: Float32Array, i: number) => [list[i * SPOT], list[i * SPOT + 1], list[i * SPOT + 6]].map((n) => Math.round(n * 100) / 100);

describe("what a scene drew", () => {
  // clip space: x, y, z, w; size in device pixels; colour, light
  const raw = new Float32Array([
    ...[0, 0, 0, 2, 6, 1, 0.5, 0, 0.8],
    ...[-1, 1, 0, 2, 4, 0, 0, 1, 1],
    ...[9, 0, 0, 1, 4, 1, 1, 1, 1], // far to the right of the canvas
  ]);
  const canvas = { width: 200, height: 100, ratio: 2 };

  it("becomes spots in CSS pixels, each under the line it stands for", () => {
    const seen = spotsFrom(raw, canvas, [1, 0, 2]);
    expect(at(seen, 1)).toEqual([100, 50, 0.8]);
    expect(seen[SPOT + 2]).toBe(3);
    expect(at(seen, 0)).toEqual([50, 25, 1]);
  });

  it("keeps what is outside dark, and near", () => {
    const [x, y, light] = at(spotsFrom(raw, canvas), 2);
    expect(light).toBe(0);
    expect(x).toBeGreaterThan(190);
    expect(x).toBeLessThan(270);
    expect(Math.abs(y - 50)).toBeLessThanOrEqual(30);
  });

  it("is dimmed where the page dims it", () => {
    const seen = spotsFrom(raw, canvas, undefined, (x) => (x < 0.5 ? 0.1 : 1));
    expect([at(seen, 0)[2], at(seen, 1)[2]]).toEqual([0.8, 0.1]);
  });
});

describe("who flies where", () => {
  const picture = (lines: boolean, ...list: [number, number, number][]): Picture => ({ spots: spots(...list), lines });

  it("sends every line to its own place", () => {
    const [a, b] = [picture(true, [1, 1, 1], [2, 2, 0]), picture(true, [8, 8, 0], [9, 9, 1])];
    expect(pair(a, b)).toEqual({ from: a.spots, to: b.spots, count: 2, lines: true });
  });

  it("shares out the places of a picture that isn't made of the lines, and both look as they should", () => {
    const few = picture(true, [1, 1, 0.5], [2, 2, 0], [3, 3, 0.7]);
    const many = picture(false, ...Array.from({ length: 5 }, (_, i): [number, number, number] => [i * 10, 0, 0.9]));
    for (const [a, b] of [[few, many], [many, few]]) {
      const { from, to, count, lines } = pair(a, b);
      expect(lines).toBe(false);
      expect(count).toBe(5);
      for (const [flown, shown] of [[from, a], [to, b]] as const) {
        const lit = (list: Float32Array) => Array.from({ length: list.length / SPOT }, (_, i) => at(list, i)).filter(([, , light]) => light > 0);
        expect(lit(flown)).toEqual(lit(shown.spots));
      }
    }
  });

  it("lets a picture come up on the spot when there is nothing to come from", () => {
    const { from, to } = pair(picture(false), picture(false, [4, 5, 1]));
    expect([at(from, 0), at(to, 0)]).toEqual([[4, 5, 0], [4, 5, 1]]);
  });

  it("lets the ones nearest to where they go leave first", () => {
    const flight = pair(picture(true, [0, 0, 1], [100, 0, 1]), picture(true, [500, 0, 1], [600, 0, 1]));
    const [x, y, first, length] = wind(flight, [10, 0], [10, 0]);
    expect([x, y]).toEqual([1, 0]);
    expect([(110 - first) / length, (10 - first) / length].map(Math.abs)).toEqual([0, 1]);
  });
});

describe("the wall", () => {
  const blocks = blocksOf(atlas, book);
  const rules = book.sections.flatMap((s) => s.chapters.flatMap((c) => c.rules));
  const cloud = pointsOf(atlas);

  it("has a block for every rule of its two seasons, under the right number", () => {
    // the wall shows 2026 and 2027: only what is new in 2028 has no block, and one empty heading
    const lost = atlas.entries.filter((_, i) => blocks[i] < 0).map((e) => e.id);
    expect(lost.filter((id) => !id.endsWith("@2028"))).toEqual(["technical:Appendix C3"]);
    for (const id of ["technical:C3.10.2", "sporting:B5.2.2", "sporting:B5.2.2@2027"]) {
      const rule = rules[blocks[atlas.index.get(id)!]];
      expect([rule[0], rule[3]]).toContain(id);
    }
    // wording for a season that isn't on the wall goes with the rule
    expect(blocks[atlas.index.get("technical:C5.2.7@2028")!]).toBe(blocks[atlas.index.get("technical:C5.2.7")!]);
  });

  it("holds the lines of a rule inside its block, and those out of sight just out of sight", () => {
    const boxes = rules.map((_, i) => ({ left: (i % 50) * 10, top: Math.floor(i / 50) * 16, width: 8, height: 14 }));
    const seen = { top: 0, bottom: 300 };
    const { spots: placed } = onBlocks(cloud, blocks, boxes, rules.map(() => [1, 1, 1]), seen);
    for (let i = 0; i < cloud.count; i += 7) {
      const box = boxes[blocks[cloud.data[i * FLOATS + 6]]];
      if (!box) continue;
      const [x, y] = at(placed, i);
      expect(x).toBeGreaterThanOrEqual(box.left);
      expect(x).toBeLessThanOrEqual(box.left + 8);
      if (box.top + 14 < 300) {
        expect(y).toBeGreaterThanOrEqual(box.top);
        expect(y).toBeLessThanOrEqual(box.top + 14);
      } else expect(y).toBeLessThanOrEqual(520);
    }
  });
});

describe("a scene that waits for the lines", () => {
  const nose = [2.6, 0.3, 0];
  const where = (frame: ReturnType<Engine["step"]>) => projectPoint(viewMatrix(frame), frame, 1280, 800, nose);

  it("shows its finished picture at once, and goes on from there", () => {
    const engine = new Engine(atlas, pointsOf(atlas));
    const settled = engine.settle(1280, 800);
    expect(settled.morph).toBe(0);
    expect(settled.traced).toBe(0); // the curves come up when the points are there
    const next = engine.step(1 / 60, 1280, 800);
    expect(Math.hypot(...where(next).slice(0, 2).map((v, k) => v - where(settled)[k]))).toBeLessThan(1);
    for (let i = 0; i < 90; i++) engine.step(1 / 60, 1280, 800);
    expect(engine.step(1 / 60, 1280, 800).traced).toBe(1);
  });

  it("waits on the map when that is what the page shows", () => {
    const engine = new Engine(atlas, pointsOf(atlas));
    engine.setMode("map");
    expect(engine.settle(1280, 800).morph).toBe(1);
  });
});
