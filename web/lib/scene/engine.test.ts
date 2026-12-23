import { readFileSync } from "node:fs";
import { beforeEach, expect, it } from "vitest";
import { type RawAtlas, parseAtlas } from "../atlas";
import { Engine } from "./engine";
import { placeLabels } from "./labels";
import { buildPoints } from "./points";
import type { Frame } from "./renderer";

const atlas = parseAtlas(JSON.parse(readFileSync("public/atlas.json", "utf8")) as RawAtlas);
const cloud = buildPoints(atlas);
const [W, H] = [1440, 860];

let engine: Engine;
beforeEach(() => {
  engine = new Engine(atlas, cloud);
});

function run(seconds: number, width = W, height = H): Frame {
  let frame = engine.step(1 / 60, width, height);
  for (let t = 1 / 60; t < seconds; t += 1 / 60) frame = engine.step(1 / 60, width, height);
  return frame;
}

it("opens by gathering the map into the car, and cruises", () => {
  expect(engine.step(1 / 60, W, H).morph).toBeGreaterThan(0.95);
  const first = run(4);
  expect(first.morph).toBe(0);
  expect(run(0.5).spin).not.toBe(first.spin);
});

it("lights up the rules that change, one season after the other", () => {
  engine.paused = true;
  run(4);
  expect(run(0.1).lit).toBe(0);
  engine.setLater(["technical:C5.2.7@2027", "sporting:B2.5.2@2027", "sporting:not-a-rule"]);
  expect(engine.later.map((i) => atlas.entries[i].id)).toEqual(["technical:C5.2.7@2027", "sporting:B2.5.2@2027"]);
  expect(run(0.5).lit).toBeGreaterThan(0.2);
  expect(run(2).lit).toBe(1);
  engine.setLater(["technical:C5.2.7@2028"]);
  expect(run(0.1).lit).toBeLessThan(0.1); // starts again
  engine.still = true;
  expect(run(0.1).lit).toBe(1); // without motion, at once
});

it("speeds up with every key press, then settles", () => {
  run(4);
  const speed = () => {
    const before = engine.step(1 / 60, W, H).travel;
    const moved = engine.step(1 / 60, W, H).travel - before;
    return ((moved + 32) % 32) * 60; // m/s; the grid repeats every 32 m
  };
  const idle = speed();
  for (let i = 0; i < 5; i++) {
    engine.throttle();
    run(0.12);
  }
  expect(speed()).toBeGreaterThan(idle * 3);
  run(6);
  expect(speed()).toBeCloseTo(idle, 0);
});

it("launches before it comes apart, and moves in on what was found", () => {
  run(4);
  engine.setMode("map");
  engine.setProgress({ searching: true, settled: false });
  expect(run(0.2).morph).toBe(0); // still a car, going faster
  const wide = run(3);
  expect(wide.morph).toBe(1);
  expect(wide.scan).toBeGreaterThan(0);

  engine.setProgress({ searching: false, settled: false });
  engine.setHits(["sporting:B6.2.4", "sporting:B6.3.4", "sporting:not-a-rule"], []);
  const close = run(4);
  expect(close.scan).toBe(0);
  expect(close.search).toBeGreaterThan(0.95);
  expect(close.distance).toBeLessThan(wide.distance * 0.8);
  const cited = atlas.index.get("sporting:B6.2.4")!;
  expect(engine.levels().size).toBe(2);
  expect(engine.levels().get(cited)).toMatchObject({ cited: 0 });

  engine.setHits(["sporting:B6.2.4", "sporting:B6.3.4"], ["sporting:B6.2.4"]);
  run(3);
  expect(engine.levels().get(cited)!.cited).toBeGreaterThan(0.95);

  // and back: nothing stays lit
  engine.setMode("car");
  engine.setHits([], []);
  expect(run(4).morph).toBe(0);
  expect(engine.levels().size).toBe(0);
});

it("changes at once, and stands still, when motion is reduced", () => {
  engine.still = true;
  const car = engine.step(1 / 60, W, H);
  expect(car.morph).toBe(0);
  const later = run(1);
  expect([later.spin, later.travel, later.yaw]).toEqual([car.spin, car.travel, car.yaw]);
  // the page draws a single frame per change here, so one step has to get all the way
  engine.setMode("map");
  engine.setHits(["sporting:B6.2.4"], ["sporting:B6.2.4"]);
  const map = engine.step(1 / 60, W, H);
  expect(map).toMatchObject({ morph: 1, search: 1 });
  expect(engine.labels.map).toBe(1);
  expect([...engine.levels().values()]).toEqual([{ found: 1, cited: 1, hovered: 0 }]);
  expect(engine.dirty).toBe(false);
});

it("tells which part or article is under the pointer", () => {
  engine.still = true;
  engine.step(1 / 60, W, H);
  expect(engine.pick(5, 5)).toBeNull();
  engine.setPart("rear-wing", true);
  engine.step(1 / 60, W, H);
  const [x, y] = engine.partOnScreen("rear-wing")!;
  expect(engine.pick(x, y)).toEqual({ part: "rear-wing" });

  engine.setMode("map");
  run(0.5);
  const index = atlas.index.get("technical:C2.3.3")!;
  const at = engine.mapOnScreen(atlas.entries[index].position)!;
  expect(engine.pick(at[0], at[1])).toEqual({ entry: index });
});

it("keeps the car beside the text on wide windows, and centred on phones", () => {
  engine.still = true;
  engine.step(1 / 60, W, H);
  expect(engine.partOnScreen("survival-cell")![0]).toBeGreaterThan(W * 0.5);
  engine.step(1 / 60, 390, 844);
  const x = engine.partOnScreen("survival-cell")![0];
  expect(x).toBeGreaterThan(100);
  expect(x).toBeLessThan(290);
});

it("places labels inside the bounds without overlaps", () => {
  const labels = Array.from({ length: 8 }, (_, i) => ({ x: 500 + (i % 3) * 10, y: 300 + i, width: 150, height: 26 }));
  const bounds = { left: 0, right: 700, top: 50, bottom: 600 };
  const places = placeLabels(labels, bounds);
  places.forEach(([x, y], i) => {
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + 150).toBeLessThanOrEqual(700);
    expect(y).toBeGreaterThanOrEqual(50);
    places.slice(i + 1).forEach(([a, b]) => expect(Math.abs(a - x) >= 150 || Math.abs(b - y) >= 26).toBe(true));
  });
});
