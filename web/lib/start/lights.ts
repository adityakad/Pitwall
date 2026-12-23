// The start itself (Art. B5.7.2): five seconds of flashing blue, five red lights one second
// apart, and a wait that only the starter knows. And what the rules make of when you go.

export const BLUE = 5000;
export const STEP = 1000;
const WAIT = [300, 3200]; // our starter; the rules leave it open

export interface Sequence {
  first: number; // when the first red light comes on, ms
  out: number; // when all go out
}

/** `blue`: how long the panels flash before the first light. `random` is from 0 to 1. */
export function sequence(now: number, random: number, blue = BLUE): Sequence {
  const first = now + blue;
  return { first, out: first + 4 * STEP + WAIT[0] + random * (WAIT[1] - WAIT[0]) };
}

export function litAt({ first, out }: Sequence, now: number): number {
  if (now < first || now >= out) return 0;
  return Math.min(5, 1 + Math.floor((now - first) / STEP));
}

export type Verdict =
  | { kind: "wait" } // the rules look from the third light on
  | { kind: "false"; lit: number }
  | { kind: "start"; ms: number };

/** Art. B5.11.1: cars must stand still "after the third red light is illuminated and before the
 * start signal is given". */
export function judge(seq: Sequence, pressed: number): Verdict {
  if (pressed >= seq.out) return { kind: "start", ms: Math.round(pressed - seq.out) };
  const lit = litAt(seq, pressed);
  return lit >= 3 ? { kind: "false", lit } : { kind: "wait" };
}

// Art. C3.10.10: how long the front wing may take from one position to the other, 2026 and 2027
export const WING_MS = 400;
export const WING_MS_2027 = 300;

/** A word on the time, measured against the rules. */
export function remark(ms: number): string {
  if (ms < 100) return "That was a guess, and a legal one: only moving before the lights go out is a false start.";
  if (ms < WING_MS_2027) return `Quicker than the front wing: it may take ${WING_MS} ms to change position, and ${WING_MS_2027} ms from 2027.`;
  if (ms < WING_MS) return `Quicker than this year's front wing, which may take ${WING_MS} ms to change position. In 2027 it gets ${WING_MS_2027} ms.`;
  return `The front wing was quicker: it may take ${WING_MS} ms to change position.`;
}

/** 214 -> "0.214" */
export const seconds = (ms: number) => (ms / 1000).toFixed(3);
