// A generic 2026-style open-wheel car (no team's design), drawn as curves in metres.
// x points forward, y up, z to the driver's right; the car stands on y = 0, centred on the
// wheelbase. The scene places its points along these curves.

import type { PartKey } from "./parts";

export type Vec3 = [number, number, number];

export interface Stroke {
  part: PartKey;
  points: Vec3[];
  weight: number; // points per metre, relative to the part's other strokes
  axle?: [number, number]; // wheels turn about this (x, y)
}

export const AXLE_FRONT = 1.7;
export const AXLE_REAR = -1.7;
const FRONT = { x: AXLE_FRONT, z: 0.8, r: 0.355, half: 0.145 };
const REAR = { x: AXLE_REAR, z: 0.765, r: 0.36, half: 0.19 };

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

/** Smooth interpolation through [x, value] stations (Catmull-Rom on irregular x). */
function curve(stations: number[][], column: number): (x: number) => number {
  const s = [...stations].sort((a, b) => a[0] - b[0]);
  return (x) => {
    let i = 0;
    while (i < s.length - 2 && x > s[i + 1][0]) i++;
    const [x0, x1] = [s[i][0], s[i + 1][0]];
    const t = Math.min(1, Math.max(0, (x - x0) / (x1 - x0)));
    const slope = (k: number) => {
      const a = s[Math.max(0, k - 1)];
      const b = s[Math.min(s.length - 1, k + 1)];
      return (b[column] - a[column]) / (b[0] - a[0] || 1);
    };
    const h = x1 - x0;
    const [m0, m1] = [slope(i) * h, slope(i + 1) * h];
    const [t2, t3] = [t * t, t * t * t];
    return (
      (2 * t3 - 3 * t2 + 1) * s[i][column] +
      (t3 - 2 * t2 + t) * m0 +
      (-2 * t3 + 3 * t2) * s[i + 1][column] +
      (t3 - t2) * m1
    );
  };
}

/** A body lofted through superellipse sections: [x, centre z, half width, bottom, top, squareness]. */
function loft(
  part: PartKey,
  stations: number[][],
  { hoops, rails, weight = 1, from = 0, to = 1 }: { hoops: number; rails: number; weight?: number; from?: number; to?: number },
): Stroke[] {
  const f = [1, 2, 3, 4, 5].map((c) => curve(stations, c));
  const xs = stations.map((s) => s[0]);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const at = (x: number, u: number): Vec3 => {
    const [zc, w, yb, yt, n] = f.map((g) => g(x));
    const a = lerp(from, to, u) * Math.PI * 2 - Math.PI / 2; // from the bottom, all the way round
    const c = Math.cos(a);
    const s = Math.sin(a);
    const z = Math.sign(c) * Math.abs(c) ** (2 / n) * w;
    const y = Math.sign(s) * Math.abs(s) ** (2 / n) * ((yt - yb) / 2) + (yt + yb) / 2;
    return [x, y, zc + z];
  };
  const out: Stroke[] = [];
  for (let i = 0; i <= hoops; i++) {
    const x = lerp(x0, x1, i / hoops);
    out.push({ part, weight, points: Array.from({ length: 41 }, (_, k) => at(x, k / 40)) });
  }
  for (let j = 0; j < rails; j++) {
    const u = j / rails;
    out.push({ part, weight, points: Array.from({ length: 49 }, (_, k) => at(lerp(x0, x1, k / 48), u)) });
  }
  return out;
}

const mirror = (strokes: Stroke[]): Stroke[] => [
  ...strokes,
  ...strokes.map((s) => ({ ...s, points: s.points.map(([x, y, z]): Vec3 => [x, y, -z]) })),
];

const line = (part: PartKey, points: Vec3[], weight = 1): Stroke => ({ part, points, weight });

function ring(part: PartKey, centre: Vec3, r: number, plane: "xy" | "yz" | "xz", weight = 1, squash = 1): Stroke {
  const points = Array.from({ length: 49 }, (_, k): Vec3 => {
    const a = (k / 48) * Math.PI * 2;
    const [c, s] = [Math.cos(a) * r, Math.sin(a) * r * squash];
    if (plane === "xy") return [centre[0] + c, centre[1] + s, centre[2]];
    if (plane === "yz") return [centre[0], centre[1] + s, centre[2] + c];
    return [centre[0] + c, centre[1], centre[2] + s];
  });
  return line(part, points, weight);
}

function box(part: PartKey, [x0, x1]: number[], [y0, y1]: number[], [z0, z1]: number[], weight = 1, slices = 0): Stroke[] {
  const face = (x: number): Vec3[] => [
    [x, y0, z0],
    [x, y0, z1],
    [x, y1, z1],
    [x, y1, z0],
    [x, y0, z0],
  ];
  const out = [line(part, face(x0), weight), line(part, face(x1), weight)];
  for (const [y, z] of [[y0, z0], [y0, z1], [y1, z1], [y1, z0]]) out.push(line(part, [[x0, y, z], [x1, y, z]], weight));
  for (let i = 1; i <= slices; i++) out.push(line(part, face(lerp(x0, x1, i / (slices + 1))), weight * 0.7));
  return out;
}

// --- the parts ----------------------------------------------------------------------------

function wheel({ x, z, r, half }: typeof FRONT): Stroke[] {
  const axle: [number, number] = [x, r];
  const spun = (s: Stroke): Stroke => ({ ...s, axle });
  const out: Stroke[] = [];
  const outer = z + half;
  const inner = z - half;
  // tread: hoops across the width, pulled in at the shoulders
  for (let i = 0; i <= 6; i++) {
    const t = i / 6;
    const shoulder = i === 0 || i === 6 ? 0.965 : 1;
    out.push(ring("wheels", [x, r, lerp(inner, outer, t)], r * shoulder, "xy", i === 0 || i === 6 ? 1.6 : 0.8));
  }
  // sidewall and rim on the outside face, a brake disc inside
  for (const [k, w] of [[0.86, 0.6], [0.7, 1.9], [0.655, 1.3], [0.2, 1.4]]) out.push(ring("wheels", [x, r, outer - 0.012], r * k, "xy", w));
  for (const k of [0.8, 0.68]) out.push(ring("wheels", [x, r, inner + 0.01], r * k, "xy", 0.9));
  for (const k of [0.5, 0.44, 0.3]) out.push(ring("wheels", [x, r, z - 0.03], r * k, "xy", 0.8));
  for (let i = 0; i < 10; i++) {
    const a = (i / 10) * Math.PI * 2;
    const b = a + 0.16;
    out.push(
      line("wheels", [
        [x + Math.cos(a) * r * 0.2, r + Math.sin(a) * r * 0.2, outer - 0.03],
        [x + Math.cos(b) * r * 0.655, r + Math.sin(b) * r * 0.655, outer - 0.012],
      ], 1.3),
    );
  }
  return out.map(spun);
}

/** Double wishbones, a push rod and a track rod: chassis pick-ups to the upright. */
function suspension(axleX: number, uprightZ: number, bodyZ: number, spread: number, high: number): Stroke[] {
  const top: Vec3 = [axleX, 0.5, uprightZ];
  const low: Vec3 = [axleX, 0.2, uprightZ];
  const arm = (from: Vec3, to: Vec3, chord: number): Stroke[] => [
    line("suspension", [[from[0] + chord, from[1], from[2]], [to[0] + chord * 0.7, to[1], to[2]]], 1.3),
    line("suspension", [[from[0] - chord, from[1], from[2]], [to[0] - chord * 0.7, to[1], to[2]]], 1.3),
  ];
  return mirror([
    ...arm([axleX + spread, high, bodyZ], top, 0.03),
    ...arm([axleX - spread, high - 0.05, bodyZ], top, 0.03),
    ...arm([axleX + spread, 0.24, bodyZ], low, 0.03),
    ...arm([axleX - spread, 0.22, bodyZ], low, 0.03),
    ...arm([axleX + 0.02, high - 0.02, bodyZ], [axleX, 0.24, uprightZ - 0.05], 0.015),
    ...arm([axleX + 0.16, 0.3, bodyZ], [axleX + 0.13, 0.33, uprightZ], 0.012),
  ]);
}

function frontWing(): Stroke[] {
  const out: Stroke[] = [];
  const span = 0.86;
  // four elements stacked back and up; each droops towards the nose and sweeps at the tips
  const elements = [
    { x: 2.74, chord: 0.2, y: 0.09, rise: 0.02 },
    { x: 2.57, chord: 0.15, y: 0.13, rise: 0.05 },
    { x: 2.44, chord: 0.12, y: 0.2, rise: 0.06 },
  ];
  elements.forEach((e, n) => {
    const at = (t: number, c: number): Vec3 => {
      const z = lerp(-span, span, t);
      const k = Math.abs(z) / span;
      const inboard = n > 0 ? Math.max(0, 0.32 - k) * 0.22 : 0;
      const arch = Math.sin(k * Math.PI) * 0.035;
      return [e.x - k * k * 0.22 - c * e.chord * (1 - k * 0.12), e.y + arch + c * e.rise + k * k * 0.03 - inboard, z];
    };
    for (const c of [0, 0.33, 0.66, 1]) {
      out.push(line("front-wing", Array.from({ length: 61 }, (_, i) => at(i / 60, c)), c === 0 || c === 1 ? 1.7 : 0.7));
    }
    for (let i = 0; i <= 26; i++) out.push(line("front-wing", [at(i / 26, 0), at(i / 26, 0.5), at(i / 26, 1)], 0.45));
  });
  // endplates
  const plate: Vec3[] = [
    [2.6, 0.05, 0.87],
    [2.5, 0.2, 0.89],
    [2.34, 0.31, 0.9],
    [2.16, 0.32, 0.91],
    [2.14, 0.06, 0.93],
    [2.36, 0.045, 0.9],
    [2.6, 0.05, 0.87],
  ];
  const inset = plate.map(([x, y, z]): Vec3 => [lerp(2.36, x, 0.62), lerp(0.17, y, 0.62), z]);
  out.push(...mirror([line("front-wing", plate, 2), line("front-wing", inset, 0.8)]));
  // pylons up to the nose
  out.push(...mirror([line("front-wing", [[2.66, 0.12, 0.08], [2.6, 0.2, 0.08]], 1.5), line("front-wing", [[2.52, 0.13, 0.08], [2.48, 0.21, 0.08]], 1.5)]));
  return out;
}

function rearWing(): Stroke[] {
  const out: Stroke[] = [];
  const half = 0.5;
  const elements = [
    { x: -2.1, y: 0.8, chord: 0.24, rise: 0.05 },
    { x: -2.31, y: 0.875, chord: 0.12, rise: 0.055 },
    { x: -2.41, y: 0.94, chord: 0.07, rise: 0.05 },
  ];
  for (const e of elements) {
    const at = (t: number, c: number): Vec3 => {
      const z = lerp(-half, half, t);
      const dip = -0.04 * (1 - (z / half) ** 2);
      return [e.x - c * e.chord, e.y + c * e.rise - Math.sin(c * Math.PI) * 0.018 + dip, z];
    };
    for (const c of [0, 0.35, 0.7, 1]) out.push(line("rear-wing", Array.from({ length: 31 }, (_, i) => at(i / 30, c)), c === 0 || c === 1 ? 1.8 : 0.8));
    for (let i = 0; i <= 16; i++) out.push(line("rear-wing", [at(i / 16, 0), at(i / 16, 0.5), at(i / 16, 1)], 0.5));
  }
  const plate: Vec3[] = [
    [-1.98, 0.95, half],
    [-2.5, 1.0, half],
    [-2.52, 0.72, half],
    [-2.36, 0.52, half - 0.03],
    [-2.3, 0.2, half - 0.05],
    [-2.12, 0.18, half - 0.05],
    [-2.1, 0.5, half - 0.03],
    [-1.97, 0.74, half],
    [-1.98, 0.95, half],
  ];
  out.push(...mirror([line("rear-wing", plate, 1.8), ...[0.25, 0.5, 0.75].map((t) => line("rear-wing", [[lerp(-1.98, -2.52, t), 0.72, half], [lerp(-1.98, -2.5, t), 0.975, half]], 0.7))]));
  // swan-neck pylon
  out.push(...mirror([line("rear-wing", [[-1.95, 0.36, 0.05], [-2.02, 0.62, 0.05], [-2.12, 0.77, 0.05]], 1.4)]));
  return out;
}

function floor(): Stroke[] {
  const plan = [
    // x, half width, height
    [1.05, 0.34, 0.1],
    [0.8, 0.6, 0.085],
    [0.45, 0.71, 0.06],
    [-0.3, 0.74, 0.055],
    [-0.95, 0.72, 0.055],
    [-1.25, 0.56, 0.06],
    [-1.6, 0.5, 0.1],
    [-2.12, 0.49, 0.27],
  ];
  const w = curve(plan, 1);
  const y = curve(plan, 2);
  const at = (x: number, k: number): Vec3 => [x, y(x), w(x) * k];
  const run = (k: number, weight: number) => line("floor", Array.from({ length: 61 }, (_, i) => at(lerp(-2.12, 1.05, i / 60), k)), weight);
  const out = [run(1, 2.2), run(-1, 2.2)];
  for (const k of [0.8, 0.6, 0.4]) out.push(run(k, 0.7), run(-k, 0.7));
  for (let i = 0; i <= 22; i++) {
    const x = lerp(-2.12, 1.05, i / 22);
    out.push(line("floor", [at(x, -1), at(x, 0), at(x, 1)], i === 0 ? 2 : 0.55));
  }
  // the plank, down the middle, and the diffuser's side walls
  for (const z of [-0.15, 0.15]) out.push(line("floor", [[1.0, 0.035, z], [-1.6, 0.035, z]], 1.6));
  out.push(...mirror([0.17, 0.33, 0.49].map((z) => line("floor", [[-1.55, 0.05, z], [-2.12, 0.05 + (z > 0.4 ? 0.02 : 0.05), z], [-2.12, 0.27, z], [-1.6, 0.1, z]], 1))));
  return out;
}

function halo(): Stroke[] {
  const out: Stroke[] = [];
  for (const [lift, tube] of [[0, 0], [0.035, 0], [0.018, 0.028]]) {
    const hoop = Array.from({ length: 61 }, (_, i): Vec3 => {
      const a = lerp(-1, 1, i / 60); // rear left, round the front, rear right
      const k = Math.cos((a * Math.PI) / 2);
      const x = lerp(-0.34, 0.6 + tube, k ** 0.62);
      const z = Math.sign(a) * Math.min(1, Math.abs(Math.sin((a * Math.PI) / 2)) ** 0.75) * (0.27 + tube);
      return [x, 0.86 + lift - 0.14 * (1 - k ** 0.5) , z];
    });
    out.push(line("halo", hoop, 2.4));
  }
  for (const z of [-0.018, 0.018]) out.push(line("halo", [[0.6, 0.87, z], [0.68, 0.76, z], [0.82, 0.61, z]], 2.6));
  // principal roll structure behind the driver's head
  for (const x of [-0.3, -0.36]) out.push(line("halo", [[x, 0.55, -0.2], [x - 0.02, 0.8, -0.13], [x - 0.04, 0.95, -0.08], [x - 0.04, 0.98, 0], [x - 0.04, 0.95, 0.08], [x - 0.02, 0.8, 0.13], [x, 0.55, 0.2]], 1.6));
  return out;
}

function powerUnit(): Stroke[] {
  const pu = "power-unit" as const;
  const out: Stroke[] = [];
  // crankcase and a 90 degree V6: two banks of three cylinders
  out.push(...box(pu, [-1.16, -0.66], [0.13, 0.27], [-0.13, 0.13], 1.2, 5));
  for (const side of [-1, 1]) {
    for (let i = 0; i < 3; i++) {
      const x = -0.76 - i * 0.155;
      for (let k = 0; k <= 5; k++) {
        const t = k / 5;
        const [y, z] = [0.29 + t * 0.17, side * (0.06 + t * 0.17)];
        const circle = Array.from({ length: 25 }, (_, j): Vec3 => {
          const a = (j / 24) * Math.PI * 2;
          const [c, s] = [Math.cos(a) * 0.058, Math.sin(a) * 0.058];
          return [x + c, y - side * s * 0.7 * side, z + s * 0.7 * side];
        });
        out.push(line(pu, circle, k === 0 || k === 5 ? 1.6 : 1));
      }
      // exhaust runner, down and back to the turbo
      out.push(line(pu, [[x, 0.42, side * 0.24], [x - 0.08, 0.34, side * 0.3], [-1.2, 0.36, side * 0.2], [-1.3, 0.42, side * 0.07]], 1.4));
    }
  }
  // turbocharger, tailpipe, MGU-K, and the energy store under the fuel cell
  for (const r of [0.1, 0.075, 0.045]) out.push(ring(pu, [-1.3, 0.44, 0], r, "yz", 1.8), ring(pu, [-1.38, 0.44, 0], r, "yz", 1.2));
  for (const a of [0, 1, 2, 3]) {
    const [c, s] = [Math.cos((a * Math.PI) / 2) * 0.05, Math.sin((a * Math.PI) / 2) * 0.05];
    out.push(line(pu, [[-1.38, 0.44 + c, s], [-1.8, 0.47 + c, s], [-2.08, 0.5 + c, s]], 1));
  }
  for (let i = 0; i <= 5; i++) out.push(ring(pu, [lerp(-0.98, -0.72, i / 5), 0.2, -0.2], 0.055, "yz", 1));
  out.push(...box(pu, [-0.56, -0.02], [0.09, 0.2], [-0.24, 0.24], 1.1, 7));
  return out;
}

function driver(): Stroke[] {
  const out: Stroke[] = [];
  for (let i = 1; i < 6; i++) {
    const a = (i / 6) * Math.PI;
    out.push(ring("survival-cell", [0.08, 0.715 + Math.cos(a) * 0.14, 0], Math.sin(a) * 0.13, "xz", 1.2));
  }
  out.push(ring("survival-cell", [0.08, 0.715, 0], 0.135, "xy", 1.6), ring("survival-cell", [0.08, 0.715, 0], 0.132, "yz", 1.3));
  return out;
}

export function carStrokes(): Stroke[] {
  const strokes: Stroke[] = [
    ...frontWing(),
    ...rearWing(),
    ...loft("nose", [
      [2.72, 0, 0.055, 0.17, 0.235, 2.3],
      [2.5, 0, 0.1, 0.185, 0.32, 2.4],
      [2.1, 0, 0.145, 0.2, 0.445, 2.6],
      [1.62, 0, 0.19, 0.215, 0.545, 2.8],
    ], { hoops: 11, rails: 12 }),
    ...loft("survival-cell", [
      [1.62, 0, 0.19, 0.215, 0.545, 2.8],
      [1.1, 0, 0.25, 0.16, 0.6, 3],
      [0.7, 0, 0.3, 0.1, 0.63, 3.2],
      [0.2, 0, 0.33, 0.08, 0.63, 3.4],
      [-0.35, 0, 0.33, 0.08, 0.6, 3.4],
    ], { hoops: 13, rails: 14 }),
    // cockpit opening
    ...[1, 1.08].map((k) =>
      line("survival-cell", Array.from({ length: 49 }, (_, i): Vec3 => {
        const a = (i / 48) * Math.PI * 2;
        return [0.2 + Math.cos(a) * 0.42 * k, 0.645 + 0.012 * k, Math.sin(a) * 0.235 * k];
      }), 2),
    ),
    ...driver(),
    ...halo(),
    ...mirror(loft("sidepods", [
      [0.38, 0.5, 0.15, 0.36, 0.565, 4],
      [0.1, 0.51, 0.19, 0.28, 0.59, 3.6],
      [-0.4, 0.47, 0.21, 0.2, 0.55, 3],
      [-0.95, 0.35, 0.2, 0.13, 0.43, 2.6],
      [-1.4, 0.23, 0.14, 0.12, 0.34, 2.4],
      [-1.75, 0.15, 0.08, 0.14, 0.29, 2.2],
    ], { hoops: 12, rails: 12 })),
    // inlets and mirrors
    ...mirror([
      line("sidepods", Array.from({ length: 41 }, (_, i): Vec3 => {
        const a = (i / 40) * Math.PI * 2;
        const sq = (v: number) => Math.sign(v) * Math.abs(v) ** 0.5;
        return [0.385, 0.475 + sq(Math.sin(a)) * 0.075, 0.5 + sq(Math.cos(a)) * 0.13];
      }), 2.2),
      ...box("survival-cell", [0.62, 0.68], [0.66, 0.72], [0.5, 0.66], 1.6),
      line("survival-cell", [[0.65, 0.66, 0.54], [0.62, 0.6, 0.33]], 1.5),
    ]),
    ...floor(),
    ...loft("engine-cover", [
      [-0.3, 0, 0.115, 0.62, 0.985, 2.3],
      [-0.6, 0, 0.17, 0.5, 0.96, 2.1],
      [-1.0, 0, 0.17, 0.42, 0.83, 1.9],
      [-1.45, 0, 0.12, 0.38, 0.66, 1.8],
      [-1.95, 0, 0.07, 0.36, 0.52, 2],
    ], { hoops: 12, rails: 14 }),
    line("engine-cover", [[-0.75, 0.93, 0], [-1.2, 0.86, 0], [-1.72, 0.8, 0], [-1.78, 0.6, 0]], 1.6),
    ...powerUnit(),
    // the fuel cell behind the driver, the gearbox behind the engine
    ...loft("fuel", [
      [-0.06, 0, 0.2, 0.22, 0.52, 4],
      [-0.3, 0, 0.23, 0.21, 0.55, 4],
      [-0.6, 0, 0.21, 0.22, 0.54, 4],
    ], { hoops: 7, rails: 12 }),
    ...loft("gearbox", [
      [-1.2, 0, 0.12, 0.14, 0.33, 4],
      [-1.6, 0, 0.1, 0.15, 0.34, 4],
      [-2.0, 0, 0.055, 0.18, 0.3, 3],
    ], { hoops: 8, rails: 10 }),
    // control units and looms along the chassis
    ...mirror(box("electronics", [0.32, 0.02], [0.24, 0.36], [0.35, 0.44], 1.6, 3)),
    ...mirror([
      line("electronics", [[2.4, 0.26, 0.05], [1.6, 0.36, 0.1], [0.95, 0.34, 0.2], [0.32, 0.3, 0.36]], 1),
      line("electronics", [[0.02, 0.3, 0.38], [-0.6, 0.24, 0.28], [-1.3, 0.22, 0.16], [-2.05, 0.28, 0.04]], 1),
    ]),
    ...box("electronics", [0.62, 0.56], [0.46, 0.57], [-0.12, 0.12], 1.8, 1), // steering wheel
    ...suspension(AXLE_FRONT, FRONT.z - FRONT.half - 0.01, 0.19, 0.27, 0.51),
    ...suspension(AXLE_REAR, REAR.z - REAR.half - 0.01, 0.11, 0.3, 0.42),
    ...mirror(wheel(FRONT)),
    ...mirror(wheel(REAR)),
  ];
  return strokes;
}

// --- the grid it stands on ------------------------------------------------------------------

// Art. B5.1.2: "staggered 1 x 1 formation and the rows on the Grid will be separated by 16
// metres", so each slot is 8 m behind the last, on the other side of the track.
const ROW = 16;
export const TRACK_LENGTH = ROW * 2; // the pattern repeats

export function gridStrokes(): Vec3[][] {
  const out: Vec3[][] = [];
  const half = TRACK_LENGTH / 2;
  const slot = (x: number, z: number) => {
    out.push([[x - 1.3, 0, z - 1.3], [x, 0, z - 1.3], [x, 0, z + 1.3], [x - 1.3, 0, z + 1.3]]);
    out.push([[x - 0.12, 0, z - 1.3], [x - 0.12, 0, z + 1.3]]);
  };
  for (let x = -half; x < half; x += ROW) {
    slot(x + 3.05, 0);
    slot(x + 3.05 + ROW / 2, -4.2);
  }
  // white lines and kerbs
  for (const [z, side] of [[2.5, 1], [-6.6, -1]]) {
    out.push([[-half, 0, z], [half, 0, z]], [[-half, 0, z + 0.12 * side], [half, 0, z + 0.12 * side]]);
    for (let x = -half; x < half; x += 1.6) {
      const [near, far] = [z + 0.3 * side, z + 0.95 * side];
      out.push([[x, 0, near], [x, 0, far], [x + 0.8, 0, far], [x + 0.8, 0, near], [x, 0, near]]);
    }
  }
  return out;
}

// --- the pit wall it drives past ------------------------------------------------------------

const WALL = { z: -9.4, height: 1.05, depth: 0.35 };

/** Where the rules that aren't about the car or the track are drawn: the people, the money and the
 * factories behind it all. A wall along the track, with a stand of screens every now and then. */
export function pitWallStrokes(): { points: Vec3[]; weight: number }[] {
  const out: { points: Vec3[]; weight: number }[] = [];
  const add = (weight: number, ...lines: Vec3[][]) => out.push(...lines.map((points) => ({ points, weight })));
  const half = TRACK_LENGTH / 2;
  const { z, height, depth } = WALL;
  for (const y of [0, height]) add(0.8, [[-half, y, z], [half, y, z]]);
  add(0.8, [[-half, height, z - depth], [half, height, z - depth]]);
  for (let x = -half; x < half; x += 2) add(0.5, [[x, 0, z], [x, height, z], [x, height, z - depth]]);

  const stand = (from: number, screens: number) => {
    const width = 0.95;
    const to = from + screens * width + 0.3;
    const [front, back, roof] = [z - 0.1, z - 1.9, 2.75];
    // roof, posts and desk
    add(1.2, [[from, roof, front + 0.35], [to, roof, front + 0.35], [to, roof + 0.22, back], [from, roof + 0.22, back], [from, roof, front + 0.35]]);
    add(0.6, [[from, roof + 0.12, front + 0.35], [to, roof + 0.12, front + 0.35]]);
    for (const x of [from + 0.1, to - 0.1]) add(0.7, [[x, height, front - 0.1], [x, roof, front - 0.1]], [[x, 0, back + 0.2], [x, roof + 0.2, back + 0.2]]);
    add(1, [[from, 1.2, front - 0.45], [to, 1.2, front - 0.45], [to, 1.2, front - 0.9], [from, 1.2, front - 0.9], [from, 1.2, front - 0.45]]);
    for (let i = 0; i < screens; i++) {
      const x = from + 0.22 + i * width;
      // two rows of screens, each with a few lines of timing on it, and a stool in front
      for (const y of [1.36, 1.98]) {
        const [w, h] = [0.82, 0.52];
        add(1.6, [[x, y, front - 0.4], [x + w, y, front - 0.4], [x + w, y + h, front - 0.4], [x, y + h, front - 0.4], [x, y, front - 0.4]]);
        for (let row = 1; row < 5; row++) {
          const end = 0.3 + 0.42 * ((i * 7 + row * 5 + (y > 1.5 ? 3 : 0)) % 6) / 5;
          add(1.1, [[x + 0.08, y + (row * h) / 5, front - 0.4], [x + 0.08 + end, y + (row * h) / 5, front - 0.4]]);
        }
      }
      const seat = Array.from({ length: 13 }, (_, k): Vec3 => {
        const a = (k / 12) * Math.PI * 2;
        return [x + 0.4 + Math.cos(a) * 0.19, 0.78, back + 0.55 + Math.sin(a) * 0.19];
      });
      add(0.8, seat, [[x + 0.4, 0, back + 0.55], [x + 0.4, 0.78, back + 0.55]]);
    }
  };
  stand(-13.5, 6);
  stand(1.8, 4);
  return out;
}
