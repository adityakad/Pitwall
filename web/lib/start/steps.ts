// The last forty minutes before a race, as the Sporting Regulations set them. The quotes are
// checked against the FIA's PDFs by tests/test_ingest_pdf.py.

import data from "@/data/start.json";

export interface StartStep {
  at: number | null; // seconds from the start of the formation lap; null once that is over
  label?: string; // shown instead of the time
  title: string;
  text: string;
  entry: string; // entry id of the article
  quote: string;
}

export const STEPS = data.steps as StartStep[];
export const FALSE_START: Pick<StartStep, "entry" | "quote"> = data.falseStart;
export const FORMATION = STEPS.findIndex((s) => s.at === 0);
export const LIGHTS = STEPS.length - 1;

export const articleOf = (step: Pick<StartStep, "entry">) => step.entry.split(":")[1];

/** 605 -> "10:05" */
export function clock(seconds: number): string {
  const s = Math.round(Math.abs(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** What the clock says at a place in the story: 1.5 is halfway from the second step to the third. */
export function clockAt(place: number): string {
  const i = Math.max(0, Math.min(STEPS.length - 1, Math.floor(place)));
  const [a, b] = [STEPS[i], STEPS[i + 1]];
  if (a.at === null) return a.label!;
  if (a.at === 0) return "Formation lap";
  return clock(a.at + (b.at! - a.at) * (place - i));
}

const REST = 0.18; // share of the way, on both sides of a step, where nothing moves

/** Where the reader is in the story, from the middle of each step on the screen. Between two
 * steps it moves evenly; near a step it rests, so there is time to read. */
export function placeFrom(middles: number[], centre: number): number {
  if (centre <= middles[0]) return 0;
  for (let i = 1; i < middles.length; i++) {
    if (centre < middles[i]) {
      const t = (centre - middles[i - 1]) / (middles[i] - middles[i - 1]);
      return i - 1 + Math.min(1, Math.max(0, (t - REST) / (1 - 2 * REST)));
    }
  }
  return middles.length - 1;
}
