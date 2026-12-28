// Where a rule belongs and which rules are close to it. Read on the server from files built with
// the map (src/pitwall/atlas.py), so article pages show it without waiting for the API.

import atlasJson from "../public/atlas.json";
import relatedJson from "../data/related.json";
import carJson from "../public/car.json";
import { type AtlasEntry, type RawAtlas, parseAtlas } from "./atlas";
import { type CarFile, carHref, slugOf } from "./car";
import { PARTS, type PartKey } from "./scene/parts";
import { SEASON } from "./season";

const atlas = parseAtlas(atlasJson as unknown as RawAtlas);
const related = (relatedJson as { related: number[][] }).related;

export interface Place {
  part: PartKey | null;
  onCar: boolean; // a technical rule: about one part, or about the whole car
  label: string; // "Floor & plank"
  rules: number; // how many rules that part has
  boxes: { name: string; href: string }[]; // that the rule says something has to fit in
}

const cars = (carJson as unknown as CarFile).seasons;

/** The boxes on /car that this rule puts something in: this season's, or else those of the season
 * the rule is from. */
function boxesOf(entryId: string): Place["boxes"] {
  const naming = (season: number) => cars[season]?.boxes.filter((b) => b.rules.some(([id]) => id === entryId)) ?? [];
  const season = [SEASON, ...Object.keys(cars).map(Number)].find((year) => naming(year).length) ?? SEASON;
  return naming(season).map((b) => ({ name: b.name, href: carHref({ season, box: slugOf(b) }) }));
}

/** The rules closest in meaning, outside the rule's own section. None for an entry newer than the
 * map. */
export function closestRules(entryId: string): AtlasEntry[] {
  const at = atlas.index.get(entryId);
  return at === undefined ? [] : related[at].map((i) => atlas.entries[i]);
}

export function placeOf(entryId: string): Place | null {
  const at = atlas.index.get(entryId);
  if (at === undefined) return null;
  const { part } = atlas.entries[at];
  const isDefinition = entryId.split(":").length > 2;
  return {
    part,
    onCar: entryId.startsWith("technical:") && !isDefinition,
    label: PARTS.find((p) => p.key === part)?.label ?? "The whole car",
    rules: (part && atlas.parts.get(part)?.rules) || 0,
    boxes: boxesOf(entryId),
  };
}
