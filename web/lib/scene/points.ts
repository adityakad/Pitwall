// One point per line of the rulebook. Every point has two homes: a place on the car (technical
// rules), on the grid under it (sporting rules) or on the pit wall it drives past (the general,
// financial and operational ones), and a place on the map of the rulebook, next to the other lines
// of its article. The renderer moves points between the two.

import type { Atlas } from "../atlas";
import { type Stroke, type Vec3, carStrokes, gridStrokes, pitWallStrokes } from "./car";
import { PARTS, type PartKey } from "./parts";

export const KIND = { body: 0, wheel: 1, ground: 2 } as const;
export const FLOATS = 12; // car xyz, map xyz, entry, part, seed, kind, axle xy

export interface PointCloud {
  count: number;
  data: Float32Array; // interleaved, FLOATS per point
  curves: Float32Array; // line segments: xyz, part, axle xy (0 when it doesn't turn)
}

/** Small seeded generator: the same rulebook always draws the same car. */
export function random(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Placed {
  position: Vec3;
  axle?: [number, number];
}

/** `count` points spread evenly along the strokes, in proportion to length times weight. */
export function along(strokes: Pick<Stroke, "points" | "weight" | "axle">[], count: number): Placed[] {
  const segments: { a: Vec3; b: Vec3; size: number; axle?: [number, number] }[] = [];
  let total = 0;
  for (const { points, weight, axle } of strokes) {
    for (let i = 1; i < points.length; i++) {
      const [a, b] = [points[i - 1], points[i]];
      const [x, y, z] = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
      const size = Math.sqrt(x * x + y * y + z * z) * weight;
      total += size;
      segments.push({ a, b, size, axle });
    }
  }
  const out: Placed[] = [];
  if (!total) return out;
  let at = 0;
  let before = 0; // weighted length of the segments already passed
  for (let i = 0; i < count; i++) {
    const target = ((i + 0.5) / count) * total;
    while (at < segments.length - 1 && before + segments[at].size < target) before += segments[at++].size;
    const { a, b, size, axle } = segments[at];
    const t = size ? Math.min(1, (target - before) / size) : 0;
    out.push({ position: [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t], axle });
  }
  return out;
}

/** The order in which `count` places are handed out: each step lands far from the ones before it, so
 * that any few rules in a row, such as those about tyres, are found all over their part and not on
 * one wheel. */
export function scattered(count: number): number[] {
  const divisor = (a: number, b: number): number => (b ? divisor(b, a % b) : a);
  let step = Math.max(1, Math.round(count * 0.618034));
  while (divisor(step, count) > 1) step++;
  return Array.from({ length: count }, (_, i) => (i * step) % count);
}

/** Rules about the whole car (mass, materials, definitions, ...) are shared out over the bodywork. */
const WHOLE_CAR: Partial<Record<PartKey, number>> = {
  "front-wing": 0.17,
  nose: 0.05,
  suspension: 0.05,
  wheels: 0.28,
  "survival-cell": 0.05,
  halo: 0.07,
  sidepods: 0.1,
  floor: 0.08,
  "engine-cover": 0.09,
  "rear-wing": 0.06,
};

let made: { atlas: Atlas; cloud: PointCloud } | null = null;

/** The same atlas gives the same points: made once, for every page that shows them. */
export function pointsOf(atlas: Atlas): PointCloud {
  if (made?.atlas !== atlas) made = { atlas, cloud: buildPoints(atlas) };
  return made.cloud;
}

export function buildPoints(atlas: Atlas): PointCloud {
  const rand = random(2026);
  const keys = PARTS.map((p) => p.key);
  const own = new Map<PartKey, number[]>(keys.map((k) => [k, []])); // entry index per point
  const shared: number[] = [];
  const ground: number[] = [];
  const wall: number[] = [];
  atlas.entries.forEach((e, i) => {
    const document = e.id.split(":", 1)[0];
    const car = e.part ? own.get(e.part)! : shared;
    const list = document === "technical" ? car : document === "sporting" ? ground : wall;
    for (let n = 0; n < e.lines; n++) list.push(i);
  });

  // interleave the shared rules evenly, so no single appendix fills one part
  const shuffled = shared.map((i) => [rand(), i]).sort((a, b) => a[0] - b[0]).map(([, i]) => i);
  let taken = 0;
  const shares = Object.entries(WHOLE_CAR) as [PartKey, number][];
  shares.forEach(([key, share], n) => {
    const end = n === shares.length - 1 ? shuffled.length : taken + Math.round(share * shuffled.length);
    own.get(key)!.push(...shuffled.slice(taken, end));
    taken = end;
  });

  const count = atlas.entries.reduce((n, e) => n + e.lines, 0);
  const data = new Float32Array(count * FLOATS);
  let at = 0;
  const gauss = () => (rand() + rand() + rand() - 1.5) * 0.82;
  const write = (index: number, part: number, kind: number, { position, axle }: Placed) => {
    const e = atlas.entries[index];
    const spread = (0.008 + 0.0065 * Math.cbrt(e.lines)) * 2;
    for (let k = 0; k < 3; k++) {
      data[at + k] = position[k];
      data[at + 3 + k] = e.position[k] + gauss() * spread;
    }
    data[at + 6] = index;
    data[at + 7] = part;
    data[at + 8] = rand();
    data[at + 9] = kind;
    data[at + 10] = axle ? axle[0] : 0;
    data[at + 11] = axle ? axle[1] : 0;
    at += FLOATS;
  };

  const strokes = carStrokes();
  keys.forEach((key, part) => {
    const lines = own.get(key)!;
    const placed = along(strokes.filter((s) => s.part === key), lines.length);
    const order = scattered(lines.length);
    lines.forEach((index, i) => {
      const place = placed[order[i]];
      write(index, part, place.axle ? KIND.wheel : KIND.body, place);
    });
  });
  const grid = along(gridStrokes().map((points) => ({ points, weight: 1 })), ground.length);
  ground.forEach((index, i) => write(index, -1, KIND.ground, grid[i]));
  const pitWall = along(pitWallStrokes(), wall.length);
  wall.forEach((index, i) => write(index, -1, KIND.ground, pitWall[i]));
  return { count, data, curves: buildCurves(strokes) };
}

function buildCurves(strokes: Stroke[]): Float32Array {
  const parts = new Map(PARTS.map((p, i) => [p.key, i]));
  const out = new Float32Array(strokes.reduce((n, s) => n + (s.points.length - 1) * 12, 0));
  let at = 0;
  for (const { part, points, axle } of strokes) {
    const index = parts.get(part)!;
    for (let i = 1; i < points.length; i++) {
      for (let k = i - 1; k <= i; k++) {
        out[at++] = points[k][0];
        out[at++] = points[k][1];
        out[at++] = points[k][2];
        out[at++] = index;
        out[at++] = axle ? axle[0] : 0;
        out[at++] = axle ? axle[1] : 0;
      }
    }
  }
  return out;
}
