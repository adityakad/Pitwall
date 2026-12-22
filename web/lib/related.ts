// Where a rule belongs and which rules are close to it. Read on the server from files built with
// the map (src/pitwall/atlas.py), so article pages show it without waiting for the API.

import atlasJson from "../public/atlas.json";
import relatedJson from "../data/related.json";
import { type AtlasEntry, type RawAtlas, parseAtlas } from "./atlas";
import { PARTS, type PartKey } from "./scene/parts";

const atlas = parseAtlas(atlasJson as unknown as RawAtlas);
const related = (relatedJson as { related: number[][] }).related;

export interface Place {
  part: PartKey | null;
  onCar: boolean; // a technical rule: about one part, or about the whole car
  label: string; // "Floor & plank"
  rules: number; // how many rules that part has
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
    rules: part ? atlas.entries.filter((e) => e.part === part).length : 0,
  };
}
