// Which part of the car each technical article governs. This decides where an article's lines are
// drawn on the car, and what a part links to when you pick it.

export const PARTS = [
  { key: "front-wing", label: "Front wing", ask: "How many sections can the front wing profiles have?" },
  { key: "nose", label: "Nose", ask: "What load must the front impact structure withstand?" },
  { key: "suspension", label: "Suspension & steering", ask: "Can the suspension be adjusted while the car is moving?" },
  { key: "wheels", label: "Wheels, tyres & brakes", ask: "How many brake discs can each wheel have?" },
  { key: "survival-cell", label: "Survival cell", ask: "What must the survival cell protect against?" },
  { key: "halo", label: "Halo & roll hoop", ask: "What tests must the secondary roll structure pass?" },
  { key: "electronics", label: "Electronics", ask: "Can teams use their own ECU?" },
  { key: "sidepods", label: "Sidepods", ask: "What is the side impact structure for?" },
  { key: "floor", label: "Floor & plank", ask: "How thick must the plank be?" },
  { key: "fuel", label: "Fuel", ask: "How cold can the fuel in the car be?" },
  { key: "power-unit", label: "Power unit", ask: "What is the engine's cubic capacity?" },
  { key: "engine-cover", label: "Engine cover", ask: "Where must the exhaust tailpipe exit?" },
  { key: "gearbox", label: "Gearbox", ask: "How many forward gears must the car have?" },
  { key: "rear-wing", label: "Rear wing", ask: "What positions can the rear wing flap have?" },
] as const;

export type PartKey = (typeof PARTS)[number]["key"];

/** Longest matching article prefix wins, so "C12.4" beats "C12". */
const GOVERNS: Record<PartKey, string[]> = {
  "front-wing": ["C3.10"],
  nose: ["C3.7", "C13.6"],
  suspension: ["C10", "C3.17"],
  wheels: ["C3.14", "C3.15", "C10.6", "C10.7", "C10.8", "C10.9", "C10.10", "C11"],
  "survival-cell": ["C12", "C13", "C14"],
  halo: ["C12.4", "C13.3"],
  electronics: ["C8"],
  sidepods: ["C3.16", "C13.5", "C7"],
  floor: ["C3.5", "C3.6"],
  fuel: ["C6", "C16"],
  "power-unit": ["C5", "C18", "Appendix C3", "Appendix C4", "Appendix C5"],
  "engine-cover": ["C3.8", "C3.9"],
  gearbox: ["C9"],
  "rear-wing": ["C3.11", "C13.7"],
};

const PREFIXES = Object.entries(GOVERNS)
  .flatMap(([key, ids]) => ids.map((id) => [id, key as PartKey] as const))
  .sort((a, b) => b[0].length - a[0].length);

/** "technical:C3.10.2" -> "front-wing"; null for rules about the whole car, and sporting rules. */
export function partFor(entryId: string): PartKey | null {
  const [document, article] = entryId.split(":");
  if (document !== "technical") return null;
  const id = article.split("@")[0];
  return PREFIXES.find(([p]) => id === p || id.startsWith(`${p}.`))?.[1] ?? null;
}
