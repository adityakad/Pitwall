import { expect, it } from "vitest";
import { describeChange, entryHref, entryIdFrom, entryLabel, listTitle, seasonLabel } from "./regulations";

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

it("describes what an approved change does", () => {
  const change = { year: 2027, until: 2027, entry_id: "sporting:B2.5.2@2027", summary: "“305km” becomes “290km”" };
  expect(describeChange({ ...change, kind: "amended" })).toBe("In 2027 only: “305km” becomes “290km”");
  expect(describeChange({ ...change, until: null, kind: "new" })).toBe("From 2027: a new article");
  const back = { year: 2028, until: null, kind: "restored" as const, summary: "" };
  expect(describeChange({ ...back, entry_id: "sporting:B2.5.2" })).toBe(
    "From 2028: the current rule applies again, word for word",
  );
  expect(describeChange({ ...back, year: 2029, entry_id: "sporting:B2.5.2@2027" })).toBe(
    "From 2029: the 2027 rule applies again, word for word",
  );
});
