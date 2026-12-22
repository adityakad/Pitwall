import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { type RawAtlas, parseAtlas } from "./atlas";
import { destinations, find } from "./palette";

const atlas = parseAtlas(JSON.parse(readFileSync("public/atlas.json", "utf8")) as RawAtlas);
const all = destinations(atlas);
const ids = (query: string, limit?: number) => find(all, query, limit).map((d) => d.id ?? d.label);

describe("the palette", () => {
  it("goes straight to an article by its number, however it is typed", () => {
    for (const query of ["B5.2.2", "b5.2.2", " Art. B5.2.2 ", "article b5.2.2", "5.2.2"]) {
      expect(find(all, query)[0]).toMatchObject({ id: "B5.2.2", href: "/regulations/sporting/B5.2.2" });
    }
  });

  it("lists a section before numbers that only begin alike", () => {
    expect(ids("5.2", 5)).toEqual(["B5.2.1", "B5.2.2", "B5.2.3", "B5.2.4", "B5.2.5"]);
    const c5 = ids("C5.2", 40);
    expect(c5.indexOf("C5.2.1")).toBeLessThan(c5.indexOf("C5.23"));
  });

  it("puts today's rule before next year's", () => {
    const [now, later] = find(all, "B5.2.2");
    expect([now.year, later.year]).toEqual([undefined, "2027"]);
  });

  it("finds parts of the car, chapters and definitions by name", () => {
    expect(find(all, "gearbox")[0]).toMatchObject({ kind: "part", href: "/?part=gearbox" });
    expect(find(all, "halo")[0]).toMatchObject({ kind: "part" });
    expect(find(all, "power unit", 20).some((d) => d.kind === "chapter")).toBe(true);
    expect(find(all, "pit lane", 20).find((d) => d.kind === "definition")).toMatchObject({ label: "Pit Lane" });
    expect(find(all, "what changes")[0].href).toBe("/regulations/changes");
  });

  it("matches words from their start, in any order", () => {
    expect(find(all, "lap recon")[0].label).toMatch(/Reconnaissance Lap/);
    expect(find(all, "xyzzy")).toEqual([]);
  });

  it("lists clauses with the same title once, and says how many there are", () => {
    const found = find(all, "parc ferme pre-race", 20);
    const titles = found.filter((d) => d.kind === "article").map((d) => `${d.id!.split(".").slice(0, 2)} ${d.label}`);
    expect(titles).toContain("B3,5 Pre-Sprint & Pre-Race Parc Fermé");
    expect(new Set(titles).size).toBe(titles.length);
    expect(find(all, "reconnaissance")[0].detail).toMatch(/^Sporting, first of \d+$/);
  });

  it("offers each page once", () => {
    for (const query of ["parc", "power", "B1", "definitions", "appendix"]) {
      const hrefs = find(all, query, 50).map((d) => d.href);
      expect(new Set(hrefs).size).toBe(hrefs.length);
    }
  });

  it("starts with pages and parts, also before the map file has loaded", () => {
    expect(find(destinations(null), "").map((d) => d.kind)).toEqual(["page", "page", "page", "page", "part", "part", "part", "part"]);
  });
});
