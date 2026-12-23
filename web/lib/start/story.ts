// What the grid looks like at each place in the story: where the cars are, who is still there,
// which lights are on, and where the camera stands. No drawing here, so it can be tested.

import type { Vec3 } from "../scene/car";

export const CARS = 22; // eleven teams, two cars each
export const YOU = 2; // the car you start: third on the grid, with someone ahead to pass

// Art. B5.1.2: a staggered grid, its rows 16 metres apart: each car stands 8 m behind the last
export const slotX = (car: number) => -8 * car;
export const slotZ = (car: number) => (car % 2 ? 2.7 : -2.7);
export const GANTRY = 12; // m ahead of pole position

const clamp = (v: number) => Math.min(1, Math.max(0, v));
const smooth = (v: number) => clamp(v) ** 2 * (3 - 2 * clamp(v));
const between = (place: number, from: number, to: number) => clamp((place - from) / (to - from));

export interface CarState {
  x: number;
  z: number;
  speed: number; // m/s, for the blur
  blankets: number; // 0..1
  engine: number; // 0..1
  shown: number; // 0..1
}

const APPROACH = 260; // m: where cars come out of the dark
/** The order in which they reach the grid: not the order they stand in. */
const ARRIVES = Array.from({ length: CARS }, (_, i) => ((i * 13 + 5) % CARS) / CARS);

/** Car `i` at a place in the story (see steps.ts). */
export function carAt(i: number, place: number): CarState {
  const home = slotX(i);
  const arrive = between(place, 0.12 + ARRIVES[i] * 0.45, 0.45 + ARRIVES[i] * 0.45);
  let x = home - APPROACH * (1 - arrive) ** 2;
  let speed = arrive < 1 ? 45 * (1 - arrive) : 0;
  let shown = smooth(arrive * 4);
  if (place > 7) {
    // away on the formation lap, front row first; back from behind
    const away = between(place, 7.04 + i * 0.008, 7.5 + i * 0.008);
    const back = between(place, 7.62 + i * 0.006, 7.84 + i * 0.006);
    x = back > 0 ? home - APPROACH * (1 - back) ** 2 : home + 320 * away ** 2;
    speed = back > 0 ? 45 * (1 - back) : 60 * away;
    shown = back > 0 ? smooth(back * 4) : 1 - smooth((away - 0.55) / 0.45);
  }
  return {
    x,
    z: slotZ(i),
    speed,
    shown,
    blankets: 1 - smooth(between(place, 2.8, 3.35)),
    engine: smooth(between(place, 4.75 + (i % 5) * 0.03, 5 + (i % 5) * 0.03)),
  };
}

export type Role = "guest" | "extra" | "crew";
/** When people of each kind start to leave the grid, and have left it. */
export const LEAVE: Record<Role, [number, number]> = {
  guest: [1.75, 2.5], // the ten-minute signal
  extra: [3.2, 4], // sixteen per team by the three-minute signal
  crew: [5, 5.9], // all gone by the fifteen-second signal
};
export const PEOPLE: Record<Role, number> = { guest: 9, extra: 6, crew: 8 }; // for each car

/** Everything that shines: five red lights, the green ones, the blue panels beside the grid. */
export interface Lamps {
  red: number; // how many
  green: number;
  blue: number;
}

export function lampsAt(place: number): Lamps {
  return { red: 0, green: place >= 6.85 && place < 7.6 ? 1 : 0, blue: place >= 7.9 && place < 8.75 ? 1 : 0 };
}

export interface Pose {
  target: Vec3;
  yaw: number; // -PI/2 looks along the track, from behind
  pitch: number;
  distance: number;
}

const POSES: Pose[] = [
  { target: [-20, 1, 0], yaw: -1.16, pitch: 0.24, distance: 44 }, // the empty grid
  { target: [-15, 0.5, 0], yaw: -0.62, pitch: 0.2, distance: 25 },
  { target: [-10, 0.9, 0.4], yaw: 0.72, pitch: 0.1, distance: 13.5 }, // in the crowd
  { target: [1.1, 0.4, -2.2], yaw: 0.62, pitch: 0.13, distance: 5.2 }, // a wheel in its blanket
  { target: [-10, 0.6, 0], yaw: 0.98, pitch: 0.34, distance: 21 },
  { target: [-0.95, 0.5, -2.7], yaw: -0.72, pitch: 0.3, distance: 5.4 }, // the engine
  { target: [-3, 0.7, -0.6], yaw: 1.36, pitch: 0.1, distance: 11 }, // face to face
  { target: [-2, 2.2, 0], yaw: -1.42, pitch: 0.13, distance: 30 }, // away under the green light
  { target: [-20, 1.2, 1.5], yaw: -0.98, pitch: 0.16, distance: 27 }, // the blue panels
  { target: [slotX(YOU) + 7, 1.9, slotZ(YOU) + 0.5], yaw: -Math.PI / 2 - 0.03, pitch: 0.1, distance: 15 }, // yours
];

const mix = (a: number, b: number, t: number) => a + (b - a) * t;

export function poseAt(place: number): Pose {
  const i = Math.min(POSES.length - 2, Math.max(0, Math.floor(place)));
  const t = smooth(place - i);
  const [a, b] = [POSES[i], POSES[i + 1]];
  return {
    target: a.target.map((v, k) => mix(v, b.target[k], t)) as Vec3,
    yaw: mix(a.yaw, b.yaw, t),
    pitch: mix(a.pitch, b.pitch, t),
    // fly over what lies between two close looks, not through it
    distance: mix(a.distance, b.distance, t) + Math.sin(t * Math.PI) * 4,
  };
}

/** How far a car has come `t` seconds after it moved off, and how fast it goes: hard at first,
 * then the air holds it back. */
export function launch(t: number): { distance: number; speed: number } {
  if (t <= 0) return { distance: 0, speed: 0 };
  const [top, tau] = [95, 6.3];
  return { distance: top * (t - tau * (1 - Math.exp(-t / tau))), speed: top * (1 - Math.exp(-t / tau)) };
}

/** The others' reactions, in seconds: the same field every time. */
export const reaction = (car: number) => 0.2 + ((car * 37 + 11) % 23) / 200;

/** The field `since` seconds after the lights went out, when you moved off `yours` seconds ago
 * (or haven't yet). Who comes up behind you on the same side goes around you. */
export function startAt(since: number, yours: number): CarState[] {
  const you = slotX(YOU) + launch(yours).distance;
  return Array.from({ length: CARS }, (_, i) => {
    const { distance, speed } = launch(i === YOU ? yours : since - reaction(i));
    const x = slotX(i) + distance;
    const passing = i > YOU && slotZ(i) === slotZ(YOU) ? 2.6 * Math.exp(-(((x - you) / 9) ** 2)) : 0;
    const shown = 1 - smooth((distance - 200) / 140);
    return { x, z: slotZ(i) + passing, speed, shown, blankets: 0, engine: 1 };
  });
}
