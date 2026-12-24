// What is drawn around the car on /car, moment by moment: the boxes it has to fit in, lines with
// measurements, and a box being built. No drawing here (see glass.ts), so it can be tested.

import type { Box, BoxStep, CarFile, CarSeason, Measure, Picture } from "../car";
import { AXLE_FRONT, GROUND, type Vec3 } from "./car";

/** The rulebook's millimetres, from the front axle and the underside of the floor -> the scene. */
export const toScene = ([x, y, z]: number[]): Vec3 => [AXLE_FRONT - x / 1000, z / 1000 + GROUND, y / 1000];

export interface Extent {
  low: Vec3;
  high: Vec3;
}

export function extentOf(picture: Picture): Extent {
  const low: Vec3 = [Infinity, Infinity, Infinity];
  const high: Vec3 = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < picture.v.length; i += 3) {
    toScene(picture.v.slice(i, i + 3)).forEach((n, k) => {
      low[k] = Math.min(low[k], n);
      high[k] = Math.max(high[k], n);
    });
  }
  return { low, high };
}

export type Paint = "ink" | "line" | "later" | "hot";

/** One picture, as it looks now. */
export interface Drawn {
  picture: number;
  paint: Paint;
  light: number; // of its lines, 0..1
  fill: number; // of its faces, 0..1
  width: number; // of its lines, in pixels
  reveal: number; // 0..1: how much of each line has been drawn
  into?: Extent; // stretched towards this extent...
  stretch?: number; // ...this far, 0..1
}

export type View = "sizes" | "boxes";

const TURN = 1.4; // seconds from one season to the other
const STEP = 1.5; // seconds for a step of the build,
const LONGEST = 24; // unless the whole build takes longer than this
const OPENING = 1.9; // seconds until the car has gathered from the map

const clamp = (n: number) => Math.min(1, Math.max(0, n));
const smooth = (n: number) => clamp(n) ** 2 * (3 - 2 * clamp(n));

/** A measurement as a picture: the line, and a mark across each end. */
export function measurePicture(line: number[][]): Picture {
  const [a, b] = line;
  const along = [0, 1, 2].findIndex((k) => a[k] !== b[k]);
  const across = along === 1 ? 0 : 1;
  const v = [...a, ...b];
  for (const end of [a, b]) {
    for (const side of [-60, 60]) {
      const mark = [...end];
      mark[across] += side;
      v.push(...mark);
    }
  }
  return { v, e: [[0, 1], [2, 3], [4, 5]], t: [] };
}

/** One box or measurement through the seasons. */
interface Thing {
  key: string;
  kind: "box" | "size";
  pictures: Partial<Record<number, number>>; // season -> picture
  level: number; // how far it has come up, 0..1
  order: number; // its turn in the opening
}

export class Garage {
  still = false; // prefers-reduced-motion: every change is immediate
  readonly pictures: Picture[];
  readonly extents: Extent[];
  readonly first: number; // the season the car is drawn for
  view: View = "sizes";
  season: number;
  private from: number; // the season before the switch was pressed
  private turn = 1;
  private clock = 0;
  private things: Thing[] = [];
  picked: string | null = null; // the code of a box, or the key of a measurement
  hovered: string | null = null;
  // --- a box being built
  step: number | null = null;
  private stepClock = 0;
  playing = false;

  constructor(
    private file: CarFile,
    season: number,
    opening = true, // wait for the car to gather, then bring everything up one after the other
  ) {
    if (!opening) this.clock = OPENING + 3;
    this.season = this.from = season;
    this.first = Math.min(...Object.keys(file.seasons).map(Number));
    this.pictures = [...file.pictures];
    const things = new Map<string, Thing>();
    for (const [year, { boxes, measures }] of Object.entries(file.seasons)) {
      const add = (key: string, kind: Thing["kind"], picture: number) => {
        const thing = things.get(key) ?? { key, kind, pictures: {}, level: 0, order: 0 };
        thing.pictures[Number(year)] = picture;
        things.set(key, thing);
      };
      for (const box of boxes) add(box.code, "box", box.shape);
      for (const { key, line } of measures) if (line) add(key, "size", this.pictures.push(measurePicture(line)) - 1);
    }
    this.extents = this.pictures.map(extentOf);
    this.things = [...things.values()];
    // they come up from the front of the car to its back
    const front = (t: Thing) => -this.extents[Object.values(t.pictures)[0]!].high[0];
    for (const kind of ["box", "size"]) {
      const own = this.things.filter((t) => t.kind === kind).sort((a, b) => front(a) - front(b));
      own.forEach((t, i) => (t.order = i / own.length));
    }
  }

  private get rules(): CarSeason {
    return this.file.seasons[this.season];
  }

  box(code: string | null = this.picked, season = this.season): Box | undefined {
    return this.file.seasons[season]?.boxes.find((b) => b.code === code);
  }

  measure(key: string | null = this.picked): Measure | undefined {
    return this.rules.measures.find((m) => m.key === key);
  }

  // --- inputs ------------------------------------------------------------------------------

  setSeason(season: number): void {
    if (season === this.season) return;
    this.from = this.season;
    this.season = season;
    this.turn = 0;
    this.build(null);
  }

  setView(view: View): void {
    this.view = view;
    this.pick(null);
  }

  pick(key: string | null): void {
    if (key !== this.picked) this.build(null);
    this.picked = key;
  }

  /** Show a step of how the picked box is made; null: the finished box. */
  build(step: number | null, playing = false): void {
    this.step = step;
    this.stepClock = 0;
    this.playing = playing;
  }

  // --- time --------------------------------------------------------------------------------

  /** The car is whole already: no need to wait for it. */
  gathered(): void {
    this.clock = Math.max(this.clock, OPENING);
  }

  /** Moves on, and says whether anything is still on the move. `onStep`: the next one came up. */
  advance(dt: number, onStep?: (step: number | null) => void): boolean {
    const { still } = this;
    this.clock = still ? 99 : this.clock + dt;
    this.turn = still ? 1 : clamp(this.turn + dt / TURN);
    let moving = this.turn < 1 || this.clock < OPENING + 3;
    for (const thing of this.things) {
      const goal = this.goal(thing);
      const wait = this.clock < OPENING + thing.order * 1.4;
      const change = still ? 1 : dt * (goal > thing.level ? 1.6 : 4);
      if (!wait || goal < thing.level) thing.level += Math.max(-change, Math.min(change, goal - thing.level));
      if (Math.abs(goal - thing.level) > 0.001) moving = true;
    }
    const box = this.box();
    if (this.step !== null && box) {
      this.stepClock += dt;
      if (this.stepClock < this.pace || this.playing) moving = true;
      if (this.playing && this.stepClock > this.pace * (still ? 1.5 : 1)) {
        const last = this.step === box.steps.length - 1;
        this.build(last ? null : this.step + 1, !last);
        onStep?.(this.step);
      }
    }
    return moving;
  }

  private get pace(): number {
    return Math.min(STEP, LONGEST / (this.box()?.steps.length ?? 1));
  }

  private goal({ key, kind }: Thing): number {
    if (kind === "size") return this.view === "sizes" ? 1 : 0;
    if (this.step !== null) return 0;
    if (this.view === "boxes") return this.picked && this.picked !== key ? 0.3 : 1;
    // where a size comes from the boxes themselves, show them
    return this.measure()?.limit === "the boxes" ? 0.6 : 0;
  }

  // --- what to draw ------------------------------------------------------------------------

  drawn(): Drawn[] {
    const out: Drawn[] = [];
    const building = this.step !== null ? this.box()?.steps[this.step] : undefined;
    for (const thing of this.things) {
      if (thing.level > 0.004) out.push(...(thing.kind === "box" ? this.drawBox(thing) : this.drawSize(thing)));
    }
    if (building) out.push(...this.drawStep(building));
    return out.filter((d) => d.light > 0.004 || d.fill > 0.004);
  }

  private drawBox(thing: Thing): Drawn[] {
    const { key, level } = thing;
    const strong = key === this.picked ? 1 : key === this.hovered ? 0.7 : 0;
    const moved = (this.box(key, Math.max(this.season, this.from))?.moved.length ?? 0) > 0;
    const later = moved ? (this.season > this.first ? smooth(this.turn) : 1 - smooth(this.turn)) : 0;
    const rest = 0.34 * (this.season > this.first && !moved && !strong ? 0.6 : 1);
    const look = {
      light: level * Math.max(rest, strong, later * 0.8),
      fill: level * Math.max(0.05, strong * 0.3, later * 0.16),
      width: 1.1 + 1.1 * Math.max(strong, later * 0.6),
      reveal: smooth(level * 1.4),
    };
    const paint: Paint = later > 0.5 ? "later" : strong ? "hot" : "line";
    const out = this.turning(thing, look, paint);
    // what it was in the season before stays as a thin outline
    const before = thing.pictures[this.first];
    if (later && before !== undefined && before !== thing.pictures[this.season]) {
      out.push({ picture: before, paint: "ink", light: 0.4 * later * level, fill: 0, width: 1, reveal: 1 });
    }
    return out;
  }

  private drawSize(thing: Thing): Drawn[] {
    const strong = thing.key === this.picked ? 1 : thing.key === this.hovered ? 0.8 : 0;
    const quiet = this.picked && !strong ? 0.45 : 1;
    const look = { light: Math.max(0.75 * quiet, strong) * thing.level, fill: 0, width: 1.6 + strong, reveal: smooth(thing.level) };
    const changed = this.season > this.first && thing.pictures[this.first] !== undefined && !this.same(thing);
    return this.turning(thing, look, changed ? "later" : strong ? "hot" : "ink");
  }

  /** A measurement that hasn't changed was still made into two pictures. */
  private same({ pictures }: Thing): boolean {
    const [a, b] = Object.values(pictures).map((p) => this.pictures[p!].v.join());
    return a === b;
  }

  /** On the way from one season to the other, the old shape stretches into the new one. */
  private turning(thing: Thing, look: Omit<Drawn, "picture" | "paint">, paint: Paint): Drawn[] {
    const [old, now] = [thing.pictures[this.from], thing.pictures[this.season]];
    const t = smooth(this.turn);
    if (t === 1 || old === now) return now === undefined ? [] : [{ ...look, picture: now, paint }];
    const part = (picture: number | undefined, other: number | undefined, stretch: number, share: number): Drawn[] =>
      picture === undefined
        ? []
        : [{ ...look, picture, paint, light: look.light * share, fill: look.fill * share, into: other === undefined ? undefined : this.extents[other], stretch }];
    return [...part(old, now, t, 1 - t), ...part(now, old, 1 - t, t)];
  }

  /** A step: what it works on, then the cut or the growth, then what it leaves. */
  private drawStep(step: BoxStep): Drawn[] {
    const t = this.still ? 1 : clamp(this.stepClock / (this.pace * 0.75));
    const out: Drawn[] = [];
    const add = (picture: number | null, paint: Paint, light: number, fill: number, more: Partial<Drawn> = {}) => {
      if (picture !== null) out.push({ picture, paint, light, fill, width: 1.6, reveal: 1, ...more });
    };
    for (const picture of step.beside) add(picture, "line", 0.28, 0.03);
    const grows = ["extrude", "cuboid", "cylinder"].includes(step.kind);
    const draws = ["polygon", "section", "plane"].includes(step.kind);
    if (draws) {
      add(step.made, "hot", 1, 0, { width: 2.4, reveal: smooth(t) });
    } else if (grows && step.made !== null) {
      const drawing = step.from[0] ?? null;
      const { low, high } = this.extents[drawing ?? step.made];
      const middle = low.map((n, k) => (n + high[k]) / 2) as Vec3;
      const into = drawing !== null ? this.extents[drawing] : { low: middle, high: middle };
      add(drawing, "hot", 1 - t, 0, { width: 2.4 });
      add(step.made, "hot", 1, 0.26, { into, stretch: 1 - smooth(t) });
    } else {
      const done = smooth((t - 0.45) / 0.55);
      for (const picture of step.from) if (picture !== step.made) add(picture, "line", 0.8 * (1 - done), 0.12 * (1 - done));
      add(step.blade, "later", Math.min(1, t * 3) * (1 - done * 0.75), 0, { width: 2, reveal: smooth(t * 2) });
      add(step.made, "hot", done || (step.from.includes(step.made) ? 1 : 0), 0.26 * done);
    }
    return out;
  }

  // --- where to look, and what is under the pointer ------------------------------------------

  /** The extent that should fill the picture: all steps of a box while it is built. */
  get focus(): Extent | null {
    const box = this.view === "boxes" ? this.box() : undefined;
    if (!box) return null;
    const used = this.step === null ? [box.shape] : box.steps.flatMap((s) => (s.made === null || s.kind === "section" ? [] : [s.made]));
    const all = used.map((p) => this.extents[p]);
    return {
      low: [0, 1, 2].map((k) => Math.min(...all.map((e) => e.low[k]))) as Vec3,
      high: [0, 1, 2].map((k) => Math.max(...all.map((e) => e.high[k]))) as Vec3,
    };
  }

  /** The box under a point of the screen. Boxes lie inside others: the smallest one wins. */
  at(x: number, y: number, project: (p: Vec3) => ArrayLike<number>): string | null {
    let best = Infinity;
    let found: string | null = null;
    for (const { code, shape } of this.rules.boxes) {
      const { v, t } = this.pictures[shape];
      const flat = Array.from({ length: v.length / 3 }, (_, i) => project(toScene(v.slice(i * 3, i * 3 + 3))));
      let area = 0;
      let inside = false;
      for (let i = 0; i < t.length; i += 3) {
        const [a, b, c] = [flat[t[i]], flat[t[i + 1]], flat[t[i + 2]]];
        const side = (p: ArrayLike<number>, q: ArrayLike<number>) => (q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0]);
        const [d, e, f] = [side(a, b), side(b, c), side(c, a)];
        if ((d >= 0 && e >= 0 && f >= 0) || (d <= 0 && e <= 0 && f <= 0)) inside = true;
        area += Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
      }
      if (inside && area < best) [best, found] = [area, code];
    }
    return found;
  }

  /** Where the label of a box or a measurement hangs. */
  anchor(key: string): Vec3 | null {
    const thing = this.things.find((t) => t.key === key);
    const picture = thing?.pictures[this.season];
    if (!thing || picture === undefined) return null;
    const { low, high } = this.extents[picture];
    if (thing.kind === "size") return low.map((n, k) => (n + high[k]) / 2) as Vec3;
    return [(low[0] + high[0]) / 2, high[1], high[2] * 0.6];
  }

  level(key: string): number {
    return this.things.find((t) => t.key === key)?.level ?? 0;
  }
}
