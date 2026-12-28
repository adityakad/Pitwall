// The car in numbers: its measurements, and the boxes it has to fit in, with the steps the rules
// give for making each. public/car.json is built offline by src/pitwall/solids.py from Appendix C2.

import { SEASON } from "./season";

/** Corners (x, y, z in mm, one after the other), the lines to draw between them, and triangles. */
export interface Picture {
  v: number[];
  e: number[][];
  t: number[];
}

/** Numbers are places in `CarFile.pictures`. */
export interface BoxStep {
  ref: string; // "4.3", its number in the appendix
  kind: string;
  text: string;
  made: number | null;
  from: (number | null)[]; // what it works on
  beside: (number | null)[]; // made before, and used later
  blade: number | null; // the plane or sheet it cuts with
}

export interface Box {
  code: string; // "RV-FLOOR-BODY"
  name: string;
  section: number;
  size: [number, number, number]; // length, width, height in mm: of one, if it has a twin
  twin: boolean; // one on each side of the car
  litres: number;
  shape: number;
  rules: [id: string, article: string][]; // that say what has to fit in it
  named: [id: string, article: string][]; // that name it for something else
  moved: string[]; // what is different from the season before
  open: boolean; // one end is given by a CAD file, and drawn longer than it is
  steps: BoxStep[];
}

export interface Measure {
  key: string;
  label: string;
  limit: string; // "at most", "at least", or "the boxes" where no article gives a limit
  value: number;
  unit: string;
  rule: string;
  article: string;
  note: string;
  line: [number, number, number][] | null; // where to draw it, in mm
}

export interface CarSeason {
  appendix: string;
  measures: Measure[];
  boxes: Box[];
  gone: string[];
}

export interface CarFile {
  seasons: Record<string, CarSeason>;
  pictures: Picture[];
}

/** What the page shows in words. The steps and the pictures are fetched for the scene. */
export type BoxSummary = Omit<Box, "steps"> & { steps: number };
export type CarNumbers = Record<string, Omit<CarSeason, "boxes"> & { boxes: BoxSummary[] }>;

export const inWords = (file: CarFile): CarNumbers =>
  Object.fromEntries(
    Object.entries(file.seasons).map(([year, season]) => [year, { ...season, boxes: season.boxes.map((b) => ({ ...b, steps: b.steps.length })) }]),
  );

/** "RV-FLOOR-BODY" -> "floor-body", for the address of the page. */
export const slugOf = (box: Pick<Box, "code">) => box.code.slice(3).toLowerCase();

export const findBox = <B extends Pick<Box, "code">>(boxes: B[], slug: string | undefined) => boxes.find((b) => slugOf(b) === slug);

const GROUPS: [label: string, articles: string[]][] = [
  ["Front wing", ["C3.10"]],
  ["Nose and cockpit", ["C3.7", "C3.13"]],
  ["Sidepods, engine cover and tail", ["C3.8", "C3.9", "C3.16"]],
  ["Floor", ["C3.5", "C3.6"]],
  ["Rear wing", ["C3.11"]],
];

/** The boxes by part of the car, going by the first of their rules that is about one. */
export function byPart<B extends Pick<Box, "rules" | "named">>(boxes: B[]): { label: string; boxes: B[] }[] {
  const place = ({ rules, named }: B) => {
    for (const [, article] of [...rules, ...named]) {
      const group = GROUPS.find(([, articles]) => articles.some((a) => article.startsWith(`${a}.`)));
      if (group) return group[0];
    }
    return "Other";
  };
  return [...GROUPS.map(([label]) => label), "Other"]
    .map((label) => ({ label, boxes: boxes.filter((b) => place(b) === label) }))
    .filter((g) => g.boxes.length);
}

export const mm = (value: number) => value.toLocaleString("en-GB");

/** "700 × 265 × 50 mm" */
export const sizeOf = (box: Pick<Box, "size">) => `${box.size.map(mm).join(" × ")} mm`;

export function carHref({ season, box, view }: { season?: number; box?: string; view?: "sizes" | "boxes" }): string {
  const query = new URLSearchParams();
  if (box) query.set("box", box);
  else if (view === "boxes") query.set("view", view);
  if (season && season !== SEASON) query.set("season", String(season));
  return `/car${query.size ? `?${query}` : ""}`;
}

let loading: Promise<CarFile | null> | null = null;

export function loadCar(): Promise<CarFile | null> {
  loading ??= fetch("/car.json")
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  return loading;
}
