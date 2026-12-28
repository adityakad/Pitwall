import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { RULE_LINES, type RawAtlas, chapterName, labelFor, parseAtlas, regions } from "../atlas";
import { carStrokes } from "./car";
import { PARTS, partFor } from "./parts";
import { FLOATS, KIND, along, buildPoints, scattered } from "./points";
import { type Frame, projectPoint, viewMatrix } from "./renderer";

const atlas = parseAtlas(JSON.parse(readFileSync("public/atlas.json", "utf8")) as RawAtlas);

it("maps technical articles to the part they govern, most specific first", () => {
  expect(partFor("technical:C3.10.2")).toBe("front-wing");
  expect(partFor("technical:C3.1.1")).toBeNull(); // not a prefix match of C3.10
  expect(partFor("technical:C12.4.1")).toBe("halo");
  expect(partFor("technical:C12.2.1")).toBe("survival-cell");
  expect(partFor("technical:C10.7.1")).toBe("wheels");
  expect(partFor("technical:C10.3.1")).toBe("suspension");
  expect(partFor("technical:Appendix C1:car-mass")).toBeNull();
  expect(partFor("sporting:B5.2.2@2027")).toBeNull();
});

it("gives every part of the car some rules and an entry to read", () => {
  for (const { key } of PARTS) expect(atlas.parts.get(key)?.lines, key).toBeGreaterThan(20);
  expect(atlas.parts.get("front-wing")?.first).toMatch(/^technical:C3\.10/);
});

it("counts the rules of a part as they are now", () => {
  const { rules, lines, first } = atlas.parts.get("gearbox")!;
  const now = atlas.entries.filter((e) => e.part === "gearbox" && labelFor(e).year === undefined);
  expect([rules, lines]).toEqual([now.length, now.reduce((n, e) => n + e.lines, 0)]);
  expect(first).toBe(now[0].id);
});

it("draws every part with finite curves inside the car's outline", () => {
  const strokes = carStrokes();
  for (const { key } of PARTS) {
    const points = strokes.filter((s) => s.part === key).flatMap((s) => s.points);
    expect(points.length, key).toBeGreaterThan(0);
    const bad = points.filter(([x, y, z]) => !(Math.abs(x) < 3 && y > -0.02 && y < 1.05 && Math.abs(z) < 0.97));
    expect(bad.slice(0, 3), key).toEqual([]);
  }
});

it("makes exactly one point per line of the rulebook", () => {
  const cloud = buildPoints(atlas);
  expect(cloud.count).toBe(atlas.lines);
  expect(cloud.data.length).toBe(cloud.count * FLOATS);
  expect(cloud.data.every(Number.isFinite)).toBe(true);

  const perEntry = new Map<number, number>();
  let ground = 0;
  for (let i = 0; i < cloud.count; i++) {
    const entry = cloud.data[i * FLOATS + 6];
    perEntry.set(entry, (perEntry.get(entry) ?? 0) + 1);
    if (cloud.data[i * FLOATS + 9] === KIND.ground) ground++;
  }
  // everything but the technical rules is around the car: on the grid, or on the pit wall
  const around = atlas.entries.filter((e) => !e.id.startsWith("technical:"));
  expect(ground).toBe(around.reduce((n, e) => n + e.lines, 0));
  expect(atlas.entries.every((e, i) => (perEntry.get(i) ?? 0) === e.lines)).toBe(true);
  expect(buildPoints(atlas).data).toEqual(cloud.data); // same rulebook, same car
});

it("spreads points by length and weight", () => {
  const placed = along(
    [
      { points: [[0, 0, 0], [1, 0, 0]], weight: 1 },
      { points: [[5, 0, 0], [5, 1, 0]], weight: 3 },
    ],
    400,
  );
  expect(placed).toHaveLength(400);
  expect(placed.filter((p) => p.position[0] === 5)).toHaveLength(300);
});

it("spreads any few rules in a row over their whole part", () => {
  expect([...scattered(12)].sort((a, b) => a - b)).toEqual(Array.from({ length: 12 }, (_, i) => i)); // each place once
  const { count, data } = buildPoints(atlas);
  const wheels = PARTS.findIndex((p) => p.key === "wheels");
  const all = [0, 0, 0, 0];
  const next = [0, 0, 0, 0]; // points of the 2027 rulebook, which light up on the page of changes
  for (let o = 0; o < count * FLOATS; o += FLOATS) {
    if (data[o + 7] !== wheels) continue;
    const wheel = (data[o] > 0 ? 0 : 2) + (data[o + 2] > 0 ? 0 : 1);
    all[wheel]++;
    if (atlas.entries[data[o + 6]].id.endsWith("@2027")) next[wheel]++;
  }
  const share = next.reduce((a, b) => a + b) / all.reduce((a, b) => a + b);
  next.forEach((lit, wheel) => expect(lit / all[wheel]).toBeCloseTo(share, 1));
});

it("projects the target to the middle of the view, plus the shift", () => {
  const frame = { yaw: 0.7, pitch: 0.3, distance: 9, target: [1, 2, 3], shift: [0.5, 0] } as unknown as Frame;
  const [x, y, depth] = projectPoint(viewMatrix(frame), frame, 800, 600, [1, 2, 3]);
  expect(x).toBeCloseTo(600, 3);
  expect(y).toBeCloseTo(300, 3);
  expect(depth).toBeCloseTo(9, 4);
});

it("knows which text is the rule, whichever season it is", () => {
  const raw = {
    chapters: [["technical", "ARTICLE C3: AERODYNAMIC COMPONENTS"]] as [string, string][],
    entries: [
      ["technical:C3.10.1", "Front Wing", 0, 4, 0, 0, 0, 2026],
      ["technical:C3.10.1@2027", "Front Wing", 0, 5, 0, 0, 0],
      ["technical:C3.10.1@2028", "Front Wing", 0, 6, 0, 0, 0],
    ] as RawAtlas["entries"],
  };
  const begun = parseAtlas(raw, 2027);
  expect(begun.entries.map((e) => labelFor(e).year)).toEqual([2026, undefined, 2028]);
  expect(begun.parts.get("front-wing")).toEqual({ rules: 1, lines: 5, first: "technical:C3.10.1@2027" });
});

it("labels entries by article and year, and definitions by name", () => {
  const byId = (id: string) => atlas.entries.find((e) => e.id === id)!;
  expect(labelFor(byId("sporting:B5.2.2@2027"))).toMatchObject({ name: "B5.2.2", year: undefined });
  expect(labelFor(byId("sporting:B5.2.2"))).toMatchObject({ name: "B5.2.2", year: 2026 });
  expect(labelFor(byId("technical:Appendix C1:car-mass"))).toEqual({ name: "Car Mass" });
  expect(chapterName("ARTICLE B4: LAP TIME CLASSIFIED SESSIONS (LTCS)")).toBe("Lap time classified sessions");
});

it("names the map's regions only where a chapter sits together", () => {
  const names = regions(atlas).map((r) => r.name);
  expect(names).toContain("Tyre limitations");
  expect(names).toContain("Brake system");
  expect(names).not.toContain("Definitions"); // spread all over the map
});

it("states the number of rules it draws", () => {
  expect(RULE_LINES).toBe(atlas.lines);
});
