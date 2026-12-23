import { describe, expect, it } from "vitest";
import { byChapter, changesHref, countByPart, filterFrom, matching, seasonsOf, tally } from "./changes";
import type { ChangedEntry, Season } from "./regulations";

const change = (id: string, year = 2027, kind: Season["kind"] = "amended", chapter = "ARTICLE C3: AERO"): ChangedEntry => ({
  entry: { id, document: id.split(":")[0], article_id: id.split(":")[1], title: null, page: 1, applies_from: year },
  family: id,
  before: null,
  chapter,
  season: { year, until: null, kind, entry_id: id, edits: [] },
  excerpts: [],
  more: 0,
});

const CHANGES = [
  change("sporting:B2.5.2", 2027, "amended", "ARTICLE B2: FORMAT"),
  change("technical:C3.10.2"),
  change("technical:C3.10.3", 2027, "moved"),
  change("technical:C4.1", 2027, "new", "ARTICLE C4: MASS"),
  change("technical:C5.2.7", 2028, "amended", "ARTICLE C5: POWER UNIT"),
];

it("reads the filter from the address, and writes it back", () => {
  const seasons = seasonsOf(CHANGES);
  expect(seasons).toEqual([2027, 2028]);
  const round = (query: Record<string, string>) => changesHref(filterFrom(query, seasons), seasons);
  expect(round({})).toBe("/regulations/changes");
  expect(round({ season: "2028" })).toBe("/regulations/changes?season=2028");
  expect(round({ in: "sporting" })).toBe("/regulations/changes?in=sporting");
  // a part of the car is always in the technical rules
  expect(round({ in: "sporting", part: "front-wing", season: "2027" })).toBe("/regulations/changes?part=front-wing");
  expect(round({ season: "2031", in: "financial", part: "steering" })).toBe("/regulations/changes");
});

describe("changes", () => {
  it("are picked by season, document and part of the car", () => {
    const ids = (filter: Parameters<typeof matching>[1]) => matching(CHANGES, filter).map((c) => c.entry.article_id);
    expect(ids({ season: 2027 })).toEqual(["B2.5.2", "C3.10.2", "C3.10.3", "C4.1"]);
    expect(ids({ season: 2027, document: "technical" })).toEqual(["C3.10.2", "C3.10.3", "C4.1"]);
    expect(ids({ season: 2027, part: "front-wing" })).toEqual(["C3.10.2", "C3.10.3"]);
    expect([...countByPart(CHANGES, 2027)]).toEqual([["front-wing", 2]]); // mass is about the whole car
    expect([...countByPart(CHANGES, 2028)]).toEqual([["power-unit", 1]]);
  });

  it("sit under their chapter, with the renumbered rules apart", () => {
    const chapters = byChapter(matching(CHANGES, { season: 2027 }));
    expect(chapters.map((c) => [c.heading, c.count, c.changes.length, c.moved.length])).toEqual([
      ["ARTICLE B2: FORMAT", 1, 1, 0],
      ["ARTICLE C3: AERO", 2, 1, 1],
      ["ARTICLE C4: MASS", 1, 1, 0],
    ]);
    expect(chapters.every((c) => c.open)).toBe(true);
    const many = Array.from({ length: 40 }, (_, i) => change(`technical:C3.${i}`));
    expect(byChapter(many)[0].open).toBe(false); // a long list starts as its chapters
    expect(byChapter(many, true)[0].open).toBe(true);
  });

  it("add up in words", () => {
    expect(tally(matching(CHANGES, { season: 2027 }))).toBe("2 reworded, 1 new and 1 renumbered");
    expect(tally(matching(CHANGES, { season: 2028 }))).toBe("1 reworded");
    expect(tally([])).toBe("");
  });
});
