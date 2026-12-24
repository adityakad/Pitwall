import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { type Box, type CarFile, byPart, carHref, findBox, inWords, sizeOf, slugOf } from "../car";
import { type Vec3, carStrokes } from "./car";
import { Garage, extentOf, measurePicture, toScene } from "./garage";
import { faceCorners, linePieces } from "./glass";

const file = JSON.parse(readFileSync("public/car.json", "utf8")) as CarFile;
const boxes = (year: number) => file.seasons[year].boxes;
const box = (code: string, year = 2026) => boxes(year).find((b) => b.code === code)!;

/** Run it until nothing moves. */
function settle(garage: Garage, seconds = 8) {
  for (let t = 0; t < seconds; t += 1 / 30) garage.advance(1 / 30);
}

describe("the car's drawing", () => {
  type Triangle = [Vec3, Vec3, Vec3];
  const solid = (b: Box): { low: Vec3; high: Vec3; triangles: Triangle[] } => {
    const picture = file.pictures[b.shape];
    const at = (i: number) => toScene(picture.v.slice(i * 3, i * 3 + 3));
    const triangles = Array.from({ length: picture.t.length / 3 }, (_, i) => [0, 1, 2].map((k) => at(picture.t[i * 3 + k])) as Triangle);
    return { ...extentOf(picture), triangles };
  };
  const minus = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

  /** A line from the point crosses the faces of a closed solid an odd number of times, if it is inside. */
  function inside(p: Vec3, { low, high, triangles }: ReturnType<typeof solid>): boolean {
    if (p.some((n, k) => n < low[k] || n > high[k])) return false;
    const along: Vec3 = [0.8147, 0.4058, 0.4134]; // in no plane that the boxes have
    let crossed = 0;
    for (const [a, b, c] of triangles) {
      const [ab, ac, ap] = [minus(b, a), minus(c, a), minus(p, a)];
      const h = cross(along, ac);
      const det = dot(ab, h);
      const u = dot(ap, h) / det;
      const q = cross(ap, ab);
      const v = dot(along, q) / det;
      if (u >= 0 && v >= 0 && u + v <= 1 && dot(ac, q) / det > 0) crossed++;
    }
    return crossed % 2 === 1;
  }

  /** Points of the car that are more than a few millimetres outside every box. */
  function sticksOut(year: number): { part: string; mm: number[] }[] {
    const solids = boxes(year).map(solid);
    const near = [0, 0.006, -0.006];
    const nudges = near.flatMap((x) => near.flatMap((y) => near.map((z): Vec3 => [x, y, z])));
    return carStrokes()
      .filter((s) => !["wheels", "suspension", "halo"].includes(s.part)) // no box in words
      .flatMap(({ part, points }) =>
        points
          .filter((p, i) => p[2] >= 0 && (i % 4 === 0 || i === points.length - 1))
          .filter((p) => !nudges.some((n) => solids.some((s) => inside([p[0] + n[0], p[1] + n[1], p[2] + n[2]], s))))
          .map((p) => ({ part, mm: [(1.7 - p[0]) * 1000, p[2] * 1000, p[1] * 1000].map(Math.round) })),
      );
  }

  it("fits in the boxes of the 2026 rules", () => expect(sticksOut(2026)).toEqual([]));

  it("no longer fits in 2027, as the page says: the floor starts further back", () => {
    const out = sticksOut(2027);
    expect(out.length).toBeGreaterThan(0);
    for (const { part, mm } of out) {
      expect(["floor", "rear-wing"]).toContain(part);
      if (part === "floor") expect(mm[0]).toBeLessThan(1230);
    }
  });
});

describe("the file", () => {
  it("has both seasons, and every number a rule", () => {
    expect(Object.keys(file.seasons)).toEqual(["2026", "2027"]);
    for (const { measures, boxes, appendix } of Object.values(file.seasons)) {
      expect(boxes.length).toBeGreaterThan(35);
      for (const m of measures) expect(m.rule, m.key).toMatch(/^technical:/);
      expect(appendix).toMatch(/^technical:Appendix C2/);
      for (const b of boxes) expect(b.steps.length, b.code).toBeGreaterThan(0);
    }
  });

  it("ends every build on the finished box", () => {
    for (const b of boxes(2026)) {
      const last = b.steps.findLast((s) => s.made !== null)!;
      expect(last.made, b.code).toBe(b.shape);
    }
  });

  it("names, groups and links boxes", () => {
    const foot = findBox(boxes(2026), "floor-foot")!;
    expect([foot.name, sizeOf(foot), foot.twin]).toEqual(["Floor foot", "700 × 265 × 50 mm", true]);
    expect(findBox(boxes(2026), undefined)).toBeUndefined();
    const groups = byPart(boxes(2026));
    expect(groups.flatMap((g) => g.boxes)).toHaveLength(boxes(2026).length);
    expect(groups.find((g) => g.boxes.includes(foot))!.label).toBe("Floor");
    expect(carHref({ season: 2027, box: slugOf(foot) })).toBe("/car?box=floor-foot&season=2027");
    expect(carHref({ season: 2026, view: "boxes" })).toBe("/car?view=boxes");
    expect(carHref({ season: 2026, view: "sizes" })).toBe("/car");
    expect(inWords(file)["2026"].boxes[0].steps).toBe(boxes(2026)[0].steps.length);
  });
});

describe("the garage", () => {
  it("shows measurements first, and the boxes when asked", () => {
    const garage = new Garage(file, 2026);
    settle(garage);
    const sizes = file.seasons[2026].measures.filter((m) => m.line).length;
    expect(garage.drawn()).toHaveLength(sizes);
    garage.setView("boxes");
    settle(garage);
    expect(garage.drawn()).toHaveLength(boxes(2026).length);
    expect(garage.drawn().every((d) => d.paint === "line")).toBe(true);
  });

  it("comes to rest: nothing is drawn while nothing moves", () => {
    const garage = new Garage(file, 2026);
    expect(garage.advance(1 / 30)).toBe(true);
    settle(garage);
    expect(garage.advance(1 / 30)).toBe(false);
  });

  it("lights the picked box, and dims the others", () => {
    const garage = new Garage(file, 2026, false);
    garage.setView("boxes");
    garage.pick("RV-PLANK");
    settle(garage);
    const { shape } = box("RV-PLANK");
    const drawn = garage.drawn();
    const plank = drawn.find((d) => d.picture === shape)!;
    expect(plank.paint).toBe("hot");
    for (const other of drawn) if (other !== plank) expect(other.light).toBeLessThan(plank.light / 4);
  });

  it("turns 2026 into 2027: what moved in amber, with its old outline", () => {
    const garage = new Garage(file, 2026, false);
    garage.setView("boxes");
    settle(garage);
    garage.setSeason(2027);
    garage.advance(0.7);
    const [was, now] = [box("RV-PLANK").shape, box("RV-PLANK", 2027).shape];
    const halfway = garage.drawn().filter((d) => d.picture === was || d.picture === now);
    expect(halfway.some((d) => d.stretch! > 0 && d.stretch! < 1)).toBe(true);
    settle(garage);
    const done = garage.drawn();
    expect(done.find((d) => d.picture === now)).toMatchObject({ paint: "later" });
    expect(done.find((d) => d.picture === was)).toMatchObject({ paint: "ink", fill: 0 });
    const amber = done.filter((d) => d.paint === "later");
    expect(amber).toHaveLength(boxes(2027).filter((b) => b.moved.length).length);
    garage.setSeason(2026);
    settle(garage);
    expect(garage.drawn().every((d) => d.paint === "line")).toBe(true);
  });

  it("builds a box step by step, and stops on the finished one", () => {
    const garage = new Garage(file, 2026, false);
    garage.setView("boxes");
    garage.pick("RV-RW-PROFILES");
    settle(garage);
    garage.build(0, true);
    const seen: (number | null)[] = [];
    for (let i = 0; i < 300; i++) garage.advance(1 / 30, (step) => seen.push(step));
    expect(seen).toEqual([1, null]);
    expect([garage.step, garage.playing]).toEqual([null, false]);
  });

  it("stays on a step until asked, and every step of every box can be drawn", () => {
    for (const year of [2026, 2027]) {
      const garage = new Garage(file, year, false);
      garage.setView("boxes");
      for (const b of boxes(year)) {
        garage.pick(b.code);
        b.steps.forEach((step, i) => {
          garage.build(i);
          garage.advance(0.4);
          for (const d of garage.drawn()) expect(garage.pictures[d.picture], `${b.code} ${step.ref}`).toBeDefined();
          garage.advance(3);
          expect(garage.step).toBe(i);
          const { low, high } = garage.focus!;
          expect(low.every((n, k) => Number.isFinite(n) && n <= high[k])).toBe(true);
        });
      }
    }
  });

  it("changes at once for people who prefer less motion", () => {
    const garage = new Garage(file, 2026);
    garage.still = true;
    garage.setView("boxes");
    garage.advance(1 / 60);
    garage.setSeason(2027);
    garage.advance(1 / 60);
    expect(garage.drawn().every((d) => d.stretch === undefined)).toBe(true);
  });

  it("picks the smallest box under the pointer", () => {
    const garage = new Garage(file, 2026, false);
    const fromTheSide = ([x, y]: Vec3) => [x * 100, y * 100, 5]; // seen from the car's right
    const [x, y] = fromTheSide(toScene([3800, 0, 800]));
    expect(garage.at(x, y, fromTheSide)).toBe("RV-RW-PROFILES"); // and not the endplate around it
    expect(garage.at(999, 999, fromTheSide)).toBeNull();
  });

  it("hangs a label in the middle of a measurement", () => {
    const garage = new Garage(file, 2026, false);
    expect(garage.anchor("wheelbase")![0]).toBeCloseTo(0);
    expect(garage.anchor("mass")).toBeNull(); // nothing to draw
  });
});

describe("what the graphics card gets", () => {
  it("lines know how far along their path they are", () => {
    const pieces = linePieces({ v: [0, 0, 0, 1000, 0, 0, 1000, 0, 3000], e: [[0, 1, 2]], t: [] });
    expect([...pieces.slice(6, 8), ...pieces.slice(14, 16)]).toEqual([0, 0.25, 0.25, 1]);
  });

  it("faces point straight out", () => {
    const corners = faceCorners({ v: [0, 0, 0, 1000, 0, 0, 0, 1000, 0], e: [], t: [0, 1, 2] });
    expect(corners).toHaveLength(18);
    expect(Math.abs(corners[4])).toBeCloseTo(1); // a flat one: up or down
  });

  it("a measurement has a mark across each end", () => {
    const { v, e } = measurePicture([[0, 1200, 0], [3400, 1200, 0]]);
    expect(e).toHaveLength(3);
    expect(v.slice(6, 12)).toEqual([0, 1140, 0, 0, 1260, 0]);
  });
});
