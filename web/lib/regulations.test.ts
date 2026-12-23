import { describe, expect, it, vi } from "vitest";
import {
  type Entry,
  type Season,
  entryHref,
  entryIdFrom,
  entryLabel,
  getDocuments,
  listTitle,
  seasonHref,
  seasonLabel,
  seasonNote,
  shownSeason,
} from "./regulations";

it("builds readable entry URLs and reads them back", () => {
  for (const id of [
    "sporting:B5.2.2",
    "sporting:B5.2.2@2027",
    "technical:Appendix C1:plank",
    "sporting:Appendix B2",
  ]) {
    const href = entryHref(id);
    const [, , document, article] = href.split("/");
    expect(entryIdFrom(document, article)).toBe(id);
    expect(entryIdFrom(document, decodeURIComponent(article))).toBe(id); // already decoded
  }
  expect(entryHref("sporting:B5.2.2@2027")).toBe("/regulations/sporting/B5.2.2@2027");
  expect(entryHref("technical:Appendix C1:plank")).toBe("/regulations/technical/Appendix%20C1%3Aplank");
  expect(entryHref("sporting:B5.2.2", "forty (40) minutes")).toBe(
    "/regulations/sporting/B5.2.2?quote=forty%20(40)%20minutes",
  );
});

it("labels entries", () => {
  const base = { id: "x", document: "sporting", page: 1, applies_from: null };
  expect(entryLabel({ ...base, article_id: "B5.2.2", title: "Reconnaissance Lap(s)" })).toBe(
    "Art. B5.2.2 · Reconnaissance Lap(s)",
  );
  expect(entryLabel({ ...base, article_id: "Appendix C1", title: null })).toBe("Appendix C1");
});

it("lists clauses by their opening words when the title is inherited", () => {
  const base = { id: "x", document: "sporting", page: 1, applies_from: null, article_id: "B5.1.2" };
  const inherited = { ...base, title: "General Provisions for TTCS", lead: "Each driver must…" };
  expect(listTitle(inherited, "B5.1 General Provisions for TTCS")).toBe("Each driver must…");
  expect(listTitle({ ...inherited, title: "Safety Car" }, "B5.13 Safety Car (SC)")).toBe("Safety Car");
  expect(listTitle({ ...inherited, title: "Own Heading" }, "B5.1 General Provisions")).toBe("Own Heading");
  expect(listTitle({ ...base, title: null }, null)).toBe("B5.1.2");
});

it("says which seasons a text applies to", () => {
  expect(seasonLabel(2027)).toBe("From 2027");
  expect(seasonLabel(2027, 2027)).toBe("2027 only");
  expect(seasonLabel(2027, 2028)).toBe("2027 to 2028");
});

describe("seasons", () => {
  const edit = { at: 3, added: 5, removed: "305km" };
  const seasons: Season[] = [
    { year: 2026, until: 2026, kind: "current", entry_id: "sporting:B2.5.2", edits: [] },
    { year: 2027, until: 2027, kind: "amended", entry_id: "sporting:B2.5.2@2027", edits: [edit] },
    { year: 2028, until: null, kind: "restored", entry_id: "sporting:B2.5.2", edits: [edit, edit] },
  ];
  const entry = (id: string, applies_from: number | null = null) => ({ id, applies_from, seasons }) as Entry;

  it("open on the text's own season, or the one asked for", () => {
    expect(shownSeason(entry("sporting:B2.5.2"))).toBe(0);
    expect(shownSeason(entry("sporting:B2.5.2"), "2028")).toBe(2);
    expect(shownSeason(entry("sporting:B2.5.2"), "2027")).toBe(0); // another text is in force then
    expect(shownSeason(entry("sporting:B2.5.2@2027", 2027))).toBe(1);
    expect(shownSeason(entry("sporting:B2.5.2@2028", 2028))).toBe(2); // a copy of the current text
    expect(shownSeason({ ...entry("sporting:B2.5.2"), seasons: undefined })).toBe(0);
  });

  it("link to each text once by its own address", () => {
    expect(seasons.map((s) => seasonHref(s, seasons))).toEqual([
      "/regulations/sporting/B2.5.2",
      "/regulations/sporting/B2.5.2@2027",
      "/regulations/sporting/B2.5.2?season=2028",
    ]);
  });

  it("say what happens to the text", () => {
    expect(seasons.map((s) => seasonNote(s, seasons))).toEqual(["in force", "1 edit", "2026 text returns"]);
    expect(seasonNote({ ...seasons[1], edits: [edit, edit] }, seasons)).toBe("2 edits");
    expect(seasonNote({ ...seasons[2], entry_id: "sporting:B2.5.2@2027" }, seasons)).toBe("2027 text returns");
    expect(seasonNote({ ...seasons[1], kind: "new" }, seasons)).toBe("new article");
  });

  it("say when the number changes, or the rule goes", () => {
    const now: Season = { year: 2026, until: 2026, kind: "current", entry_id: "sporting:B8.2.9", article_id: "B8.2.9", edits: [] };
    const next = (kind: Season["kind"], article_id: string, edits = [edit]) => {
      const season: Season = { ...now, year: 2027, until: null, kind, article_id, edits };
      return seasonNote(season, [now, season]);
    };
    expect(seasonNote(now, [now])).toBe("in force");
    expect(seasonNote(now, [now, { ...now, year: 2027, kind: "moved", article_id: "B8.2.7" }])).toBe("in force as B8.2.9");
    expect(next("moved", "B8.2.7", [])).toBe("now B8.2.7");
    expect(next("amended", "B8.2.7")).toBe("now B8.2.7, 1 edit");
    expect(next("amended", "B8.2.9")).toBe("1 edit");
    expect(next("removed", "B8.2.9", [])).toBe("removed");
  });

  it("never open on the season a rule is gone", () => {
    const gone: Season = { year: 2027, until: null, kind: "removed", entry_id: "sporting:B8.2.4", edits: [] };
    const only = { id: "sporting:B8.2.4", applies_from: null, seasons: [{ ...seasons[0], entry_id: "sporting:B8.2.4" }, gone] };
    expect(shownSeason(only as unknown as Entry, "2027")).toBe(0);
  });
});

it("keeps the text of the edition before for a minute only, while the API is being deployed", async () => {
  const fetched = vi.fn(async (url: string, _options: { next: { revalidate: number } }) =>
    url.includes("edition=") ? new Response("{}", { status: 409 }) : Response.json([{ key: "sporting" }]),
  );
  vi.stubGlobal("fetch", fetched);
  expect(await getDocuments()).toEqual([{ key: "sporting" }]);
  expect(fetched.mock.calls.map(([, options]) => options.next.revalidate)).toEqual([3600, 60]);
  fetched.mockImplementation(async () => Response.json([]));
  await getDocuments();
  expect(fetched).toHaveBeenCalledTimes(3); // the right edition is asked for once
  vi.unstubAllGlobals();
});
