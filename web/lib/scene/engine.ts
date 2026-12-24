// What the scene does over time: the camera, the car's speed, the change between car and map,
// and what is lit. No drawing and no DOM here, so it can be tested by stepping it.

import type { Atlas } from "../atlas";
import { TRACK_LENGTH, type Vec3 } from "./car";
import { PARTS, type PartKey } from "./parts";
import { FLOATS, KIND, type PointCloud } from "./points";
import { type Frame, FOV, mapPosition, projectPoint, viewMatrix } from "./renderer";

interface View {
  yaw: number; // 0 looks at the car's right side, positive turns towards its nose
  pitch: number;
  zoom: number;
}

const HERO: View = { yaw: 0.62, pitch: 0.2, zoom: 1 };
const CENTRE: Vec3 = [0.12, 0.42, 0];
const MAP_CENTRE: Vec3 = [0, 0.7, 0];

/** Where to look from for each part, and the point its label hangs on. */
const PART_VIEWS: Record<PartKey, View & { anchor: Vec3 }> = {
  "front-wing": { yaw: 1.02, pitch: 0.24, zoom: 1.25, anchor: [2.5, 0.24, 0.5] },
  nose: { yaw: 0.85, pitch: 0.24, zoom: 1.25, anchor: [2.2, 0.47, 0] },
  suspension: { yaw: 0.8, pitch: 0.42, zoom: 1.3, anchor: [1.7, 0.48, 0.42] },
  wheels: { yaw: 0.38, pitch: 0.12, zoom: 1.2, anchor: [1.7, 0.71, 0.8] },
  "survival-cell": { yaw: 0.5, pitch: 0.34, zoom: 1.25, anchor: [0.95, 0.64, 0.1] },
  halo: { yaw: 0.72, pitch: 0.3, zoom: 1.35, anchor: [0.35, 0.88, 0.24] },
  electronics: { yaw: 0.22, pitch: 0.3, zoom: 1.3, anchor: [0.17, 0.36, 0.44] },
  sidepods: { yaw: 0.48, pitch: 0.36, zoom: 1.25, anchor: [0.05, 0.58, 0.55] },
  floor: { yaw: 0.2, pitch: 0.62, zoom: 1.15, anchor: [-0.5, 0.1, 0.73] },
  fuel: { yaw: -0.05, pitch: 0.42, zoom: 1.4, anchor: [-0.33, 0.55, 0.1] },
  "power-unit": { yaw: -0.3, pitch: 0.36, zoom: 1.4, anchor: [-0.9, 0.47, 0.22] },
  "engine-cover": { yaw: -0.35, pitch: 0.28, zoom: 1.3, anchor: [-0.8, 0.92, 0.02] },
  gearbox: { yaw: -0.75, pitch: 0.42, zoom: 1.4, anchor: [-1.6, 0.34, 0.05] },
  "rear-wing": { yaw: -1.0, pitch: 0.2, zoom: 1.25, anchor: [-2.25, 0.89, 0.3] },
};

export const WIDE = 960; // px: from here the text sits beside the scene, not over it
export const columnWidth = (width: number) => Math.min(width * 0.47, 760);

const CRUISE = 5; // m/s when nothing happens
const LAUNCH = 75;
const HOLD = 0.3; // seconds of launch before the car comes apart

interface Hit {
  index: number;
  delay: number;
  found: number;
  cited: number;
  goal: { found: number; cited: number };
}

export class Engine {
  still = false; // prefers-reduced-motion: every change is immediate
  paused = false; // no movement of its own; still reacts
  compact = false; // a small picture beside a text: fill it, and draw finer points
  bright = 1; // how much of its light the car keeps, when something drawn over it matters more
  aside = 0; // the share of a compact picture's width, from the left, that a text covers
  dirty = true; // something changed since the last frame was drawn

  private mode: "car" | "map" = "car";
  private searching = false;
  private settled = false; // an answer is on screen
  private part: PartKey | null = null;
  private morph = 1; // the page opens with the map gathering into the car
  private hold = 0;
  private energy = 0;
  private speed = 0;
  private travel = 0;
  private spin = 0;
  private time = 0;
  private select = 0;
  private selected = -1;
  private search = 0;
  private scan = 0;
  private opacity = 1;
  private goal: View = { ...HERO };
  private camera: { yaw: number; pitch: number; distance: number; target: Vec3 } | null = null;
  private focus: Vec3 = CENTRE;
  private room: [number, number] | null = null; // metres to fit in view, when not the whole car
  private hits: Hit[] = [];
  later: number[] = []; // entries that change in a later season, lit on the car
  private lit = 0;
  private traced = 1;
  private hovered = -1;
  private hoverLevel = 0;
  private frame: Frame | null = null;
  private view: Float32Array | null = null;
  private size: [number, number] = [1, 1];

  constructor(
    private atlas: Atlas,
    private cloud: PointCloud,
  ) {}

  // --- inputs ------------------------------------------------------------------------------

  setMode(mode: "car" | "map"): void {
    if (mode === this.mode) return;
    this.mode = mode;
    this.dirty = true;
    this.part = null;
    this.focus = mode === "car" ? CENTRE : MAP_CENTRE;
    if (mode === "map") {
      this.hold = this.still ? 0 : HOLD;
      this.goal = { yaw: this.goal.yaw + 0.5, pitch: 0.32, zoom: 1 };
    } else {
      this.goal = { ...HERO };
    }
  }

  /** `searching`: nothing found yet. `settled`: an answer is on screen. */
  setProgress({ searching, settled }: { searching: boolean; settled: boolean }): void {
    this.searching = searching;
    this.settled = settled;
    this.dirty = true;
  }

  /** Light up a part; `look` also turns the camera to it. */
  setPart(part: PartKey | null, look: boolean): void {
    this.part = part;
    this.dirty = true;
    if (!look) return;
    if (part && this.compact) {
      this.goal = { ...PART_VIEWS[part], zoom: 1 }; // the part, with the whole car around it
    } else if (part) {
      const { anchor, ...view } = PART_VIEWS[part];
      this.goal = { ...view };
      this.focus = CENTRE.map((c, i) => c + (anchor[i] - c) * 0.42) as Vec3;
    } else {
      this.goal.zoom = 1; // step back, but keep the angle someone may have turned it to
      this.focus = this.mode === "car" ? CENTRE : this.focus;
    }
  }

  /** Look at a place on the car with `room` metres around it; null: the whole car. */
  look(at: { yaw: number; pitch: number; focus: Vec3; room: [number, number] } | null): void {
    this.dirty = true;
    this.room = at && at.room;
    this.focus = at ? at.focus : CENTRE;
    this.goal = at ? { yaw: at.yaw, pitch: at.pitch, zoom: 1 } : { ...HERO };
  }

  /** Entry ids found by the search and cited by the answer, best first. */
  setHits(found: string[], cited: string[]): void {
    const before = new Map(this.hits.map((h) => [h.index, h]));
    const citedSet = new Set(cited);
    const wanted = [...new Set([...cited, ...found])].flatMap((id) => this.atlas.index.get(id) ?? []);
    const next = wanted.map((index, i): Hit => {
      const old = before.get(index);
      before.delete(index);
      const isCited = citedSet.has(this.atlas.entries[index].id);
      return {
        index,
        delay: old ? 0 : 0.35 + i * 0.09,
        found: old?.found ?? 0,
        cited: old?.cited ?? 0,
        goal: { found: isCited ? 1 : cited.length ? 0.55 : 1, cited: isCited ? 1 : 0 },
      };
    });
    for (const old of before.values()) next.push({ ...old, delay: 0, goal: { found: 0, cited: 0 } });
    this.hits = next;
    this.dirty = true;
  }

  /** Light up the rules that change in a later season, from none to all. */
  setLater(ids: string[]): void {
    this.later = ids.flatMap((id) => this.atlas.index.get(id) ?? []);
    this.lit = 0;
    this.dirty = true;
  }

  hoverEntry(id: string | null): void {
    this.hovered = id ? (this.atlas.index.get(id) ?? -1) : -1;
    this.dirty = true;
  }

  /** A key was pressed in the question box: a touch of throttle. */
  throttle(): void {
    this.energy = Math.min(1, this.energy + 0.22);
    this.dirty = true;
  }

  drag(dx: number, dy: number): void {
    this.goal.yaw -= dx * 0.0065;
    this.goal.pitch = Math.min(1.35, Math.max(-0.06, this.goal.pitch + dy * 0.005));
    this.dirty = true;
  }

  // --- time --------------------------------------------------------------------------------

  /** Go straight to the picture everything is moving towards. The lines of the rules arrive there
   * from another page (lib/flight); the curves of the car come up when they have. */
  settle(width: number, height: number): Frame {
    const { still } = this;
    this.still = true;
    this.hold = 0;
    this.traced = 0;
    const frame = this.step(0, width, height);
    this.still = still;
    return frame;
  }

  step(dt: number, width: number, height: number): Frame {
    const { still, paused } = this;
    const ease = (rate: number) => (still ? 1 : 1 - Math.exp(-rate * dt));
    const wide = width >= WIDE;
    const onMap = this.mode === "map";
    if (!paused && !still) this.time += dt;

    // speed
    this.hold = Math.max(0, this.hold - dt);
    this.energy = Math.max(0, this.energy - dt * 0.55);
    const want = onMap ? (this.hold > 0 ? LAUNCH : 0) : (paused ? 0 : CRUISE) + this.energy * 55;
    this.speed += (want - this.speed) * ease(onMap ? 6 : want > this.speed ? 3.5 : 1.4);
    if (still) this.speed = 0;
    this.travel = (this.travel + this.speed * dt) % TRACK_LENGTH;
    this.spin = (this.spin + (this.speed * dt) / 0.36) % (Math.PI * 2);

    // car <-> map
    const morphGoal = onMap && this.hold === 0 ? 1 : onMap ? this.morph : 0;
    const step = still ? 1 : dt / (onMap ? 1.8 : 2.4);
    this.morph += Math.max(-step, Math.min(step, morphGoal - this.morph));

    // what is lit
    if (this.part) this.selected = PARTS.findIndex((p) => p.key === this.part);
    this.select += ((this.part ? 1 : 0) - this.select) * ease(7);
    const lit = this.hits.some((h) => h.goal.found > 0);
    this.search += ((onMap && lit ? 1 : 0) - this.search) * ease(3);
    for (const hit of this.hits) {
      hit.delay -= dt;
      if (hit.delay > 0 && !still) continue;
      hit.found += (hit.goal.found - hit.found) * ease(5);
      hit.cited += (hit.goal.cited - hit.cited) * ease(4);
    }
    this.hits = this.hits.filter((h) => h.goal.found > 0 || h.found > 0.01);
    this.traced = Math.min(1, this.traced + dt / 0.9);
    if (this.later.length) this.lit = still ? 1 : Math.min(1, this.lit + dt / 1.8);
    this.hoverLevel += ((this.hovered >= 0 ? 1 : 0) - this.hoverLevel) * ease(12);
    this.scan = onMap && this.searching && !still ? (this.scan + dt * 0.75) % 1.5 : 0;
    this.opacity += ((onMap && this.settled && !wide ? 0.32 : this.bright) - this.opacity) * ease(4);

    // camera: frame the car, the whole map, or the lit part of it
    const aspect = width / height;
    const column = wide ? columnWidth(width) / width : 0;
    let room: number; // share of the width to fill
    let need: [number, number]; // metres to fit: width, height
    let shift: [number, number];
    let target = this.focus;
    let rate = 2.6;
    if (onMap) {
      room = wide ? 1 - column : 1;
      shift = wide ? [column, 0] : [0, this.compact ? 0 : -0.02];
      need = [5.6, 5.4];
      const goals = this.hits.filter((h) => h.goal.found > 0);
      if (goals.length) {
        const total = goals.reduce((n, h) => n + (h.goal.cited ? 3 : 1), 0);
        const at = (h: Hit) => mapPosition(this.atlas.entries[h.index].position);
        target = [0, 1, 2].map((k) => goals.reduce((n, h) => n + at(h)[k] * (h.goal.cited ? 3 : 1), 0) / total) as Vec3;
        const reach = Math.max(...goals.map((h) => Math.hypot(...at(h).map((v, k) => v - target[k]))));
        const across = Math.min(5.6, Math.max(this.compact ? 1.7 : 2.9, reach * 2.1 + 0.9));
        need = [across, across];
        rate = 1.6;
      }
      // slow turn, except where the map is only a backdrop to the text
      if (!paused && !still && (wide || !this.settled)) this.goal.yaw += dt * 0.05;
    } else {
      room = this.compact ? 1 - this.aside : wide ? 0.6 : 1;
      shift = this.compact ? [this.aside, 0] : wide ? [0.36, 0.05] : [0, 0.08];
      need = this.room ?? (this.compact ? [6.5, 2.6] : [5.4, 2.4]);
    }
    const seen = 2 / FOV; // metres of height seen per metre of distance
    const zoom = onMap ? 1 : 1 + (this.goal.zoom - 1) * (wide ? 1 : 0.6);
    const distance = Math.max(need[0] / (seen * aspect * room), need[1] / (seen * 0.8)) / zoom;
    const drift = onMap || paused || still ? 0 : Math.sin(this.time * 0.3) * 0.07;
    const yaw = this.goal.yaw + drift;
    this.camera ??= { yaw: yaw + 0.9, pitch: 0.5, distance: distance * 1.15, target: [...CENTRE] };
    const c = this.camera;
    c.yaw += (yaw - c.yaw) * ease(rate * 1.4);
    c.pitch += (this.goal.pitch - c.pitch) * ease(rate * 1.4);
    c.distance += (distance - c.distance) * ease(rate);
    c.target = c.target.map((v, k) => v + (target[k] - v) * ease(rate)) as Vec3;
    const previous = this.frame?.shift ?? shift;
    const resized = this.size[0] !== width || this.size[1] !== height;
    const slide = resized ? 1 : ease(rate);

    this.size = [width, height];
    this.frame = {
      yaw: c.yaw,
      pitch: c.pitch,
      distance: c.distance,
      target: c.target,
      shift: [previous[0] + (shift[0] - previous[0]) * slide, previous[1] + (shift[1] - previous[1]) * slide],
      morph: this.morph,
      spin: this.spin,
      travel: this.travel,
      time: this.time,
      selected: this.selected,
      select: this.select,
      search: this.search,
      scan: this.scan,
      opacity: this.opacity,
      lit: this.lit,
      traced: this.traced,
      // up close, points would grow into blots
      fine: (this.compact && height < 480 ? 0.5 + 0.25 * Math.max(this.morph, this.lit) : 1) * (this.room ? Math.min(1, c.distance / 9) : 1),
    };
    this.view = viewMatrix(this.frame);
    this.dirty = false;
    return this.frame;
  }

  levels(): Map<number, { found: number; cited: number; hovered: number }> {
    const out = new Map(this.hits.map((h) => [h.index, { found: h.found, cited: h.cited, hovered: 0 }]));
    if (this.hovered >= 0) {
      out.set(this.hovered, { found: 0, cited: 0, ...out.get(this.hovered), hovered: this.hoverLevel });
    }
    return out;
  }

  // --- where things are on screen, for labels and the pointer ----------------------------------

  /** Settled enough to hang labels on: 0 while points are on the move. */
  get labels(): { car: number; map: number } {
    return { car: Math.max(0, 1 - this.morph * 5), map: Math.max(0, this.morph * 4 - 3) };
  }

  private toScreen(p: ArrayLike<number>, o = 0): [number, number, number] {
    return projectPoint(this.view!, this.frame!, this.size[0], this.size[1], p, o);
  }

  partOnScreen(part: PartKey): [number, number] | null {
    if (!this.frame) return null;
    const [x, y] = this.toScreen(PART_VIEWS[part].anchor);
    return [x, y];
  }

  mapOnScreen(position: readonly [number, number, number]): [number, number] | null {
    if (!this.frame) return null;
    const [x, y] = this.toScreen(mapPosition(position));
    return [x, y];
  }

  /** A place in the scene -> [x, y, depth] on the canvas. */
  project(p: Vec3): [number, number, number] {
    return this.toScreen(p);
  }

  /** What is under the pointer: a part of the car, or an entry on the map. */
  pick(x: number, y: number): { part: PartKey } | { entry: number } | null {
    if (!this.frame) return null;
    let best = 18 * 18;
    let found: { part: PartKey } | { entry: number } | null = null;
    const consider = ([sx, sy, depth]: [number, number, number], hit: () => typeof found) => {
      const d = (sx - x) ** 2 + (sy - y) ** 2 + depth * 2; // of two equally close, the nearer
      if (d < best) {
        best = d;
        found = hit();
      }
    };
    if (this.morph < 0.05) {
      const { data, count } = this.cloud;
      for (let i = 0; i < count; i++) {
        const o = i * FLOATS;
        if (data[o + 9] === KIND.ground) continue;
        consider(this.toScreen(data, o), () => ({ part: PARTS[data[o + 7]].key }));
      }
    } else if (this.morph > 0.95) {
      this.atlas.entries.forEach((e, i) => consider(this.toScreen(mapPosition(e.position)), () => ({ entry: i })));
    }
    return found;
  }
}
