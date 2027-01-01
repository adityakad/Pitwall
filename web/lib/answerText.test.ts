import { describe, expect, it } from "vitest";
import { answer } from "@/test/fixtures";
import {
  citationAnchor,
  formatCost,
  groupCitations,
  pagesLabel,
  points,
  referencedCard,
  segments,
  sentences,
  spoken,
} from "./answerText";

describe("segments", () => {
  it("finds article references, with the year of approved changes", () => {
    const parts = segments("Forty minutes (Art. B5.2.2). From 2027 it changes (Art. B5.2.2, from 2027).");
    expect(parts.filter((p) => p.kind === "article")).toEqual([
      { kind: "article", text: "Art. B5.2.2", articleId: "B5.2.2", year: null },
      { kind: "article", text: "Art. B5.2.2, from 2027", articleId: "B5.2.2", year: 2027 },
    ]);
    expect(parts.map((p) => p.text).join("")).toBe(
      "Forty minutes (Art. B5.2.2). From 2027 it changes (Art. B5.2.2, from 2027).",
    );
  });

  it("handles Article, appendices and text without references", () => {
    const parts = segments("See Article C3.10.1 and Art. Appendix C1.");
    expect(parts.filter((p) => p.kind === "article").map((p) => p.kind === "article" && p.articleId)).toEqual([
      "C3.10.1",
      "Appendix C1",
    ]);
    expect(segments("No references here.")).toEqual([{ kind: "text", text: "No references here." }]);
  });
});

it("links a clause to its article", () => {
  const parts = segments("A penalty (Art. B1.6.2.b.i). See Art. C3.6.1.d, from 2027.");
  expect(parts.filter((p) => p.kind === "article")).toEqual([
    { kind: "article", text: "Art. B1.6.2.b.i", articleId: "B1.6.2", year: null },
    { kind: "article", text: "Art. C3.6.1.d, from 2027", articleId: "C3.6.1", year: 2027 },
  ]);
  // a sentence that starts right after the reference is not a clause
  expect(segments("See Art. B5.2.2. Then stop.")[1].text).toBe("Art. B5.2.2");
});

it("reads which version a reference means, however it is written", () => {
  const read = (text: string) =>
    segments(text).flatMap((p) => (p.kind === "article" ? [[p.text, p.articleId, p.year]] : []));
  expect(read("290km (Art. B2.5.2, 2027 version).")).toEqual([["Art. B2.5.2, 2027 version", "B2.5.2", 2027]]);
  expect(read("290km (Art. B2.5.2, in 2027).")).toEqual([["Art. B2.5.2, in 2027", "B2.5.2", 2027]]);
  expect(read("Two (Art. B8.2.2 f.).")).toEqual([["Art. B8.2.2 f.", "B8.2.2", null]]);
  expect(read("One second (Art. B5.7.2 b.i).")).toEqual([["Art. B5.7.2 b.i", "B5.7.2", null]]);
  expect(read("Later (Art. B5.7.2 b. ii.).")).toEqual([["Art. B5.7.2 b. ii.", "B5.7.2", null]]);
  expect(read("Two (Art. B8.2.2f, 2027 version).")).toEqual([["Art. B8.2.2f, 2027 version", "B8.2.2", 2027]]);
  // words after a reference are not clauses
  expect(read("Art. B1.7.1 allows a change.")).toEqual([["Art. B1.7.1", "B1.7.1", null]]);
});

it("finds the card a reference points at", () => {
  const cards = groupCitations(answer().citations); // the current rule and the 2027 change
  const from = (year: number | null) => referencedCard(cards, "B5.2.2", year)?.applies_from;
  expect(from(null)).toBeNull();
  expect(from(2027)).toBe(2027);
  expect(from(2026)).toBeNull(); // "2026 version": the current rule
  expect(referencedCard([cards[1]], "B5.2.2", null)?.applies_from).toBe(2027); // the only one cited
  expect(referencedCard(cards, "B9.9.9", null)).toBeUndefined();
  const over = { ...cards[0], entry_id: "sporting:B5.2.2@2025", applies_from: 2025, again_from: 2028 };
  expect(referencedCard([...cards, over], "B5.2.2", 2028)?.entry_id).toBe(over.entry_id); // it returns then
});

it("groups quotes by article version", () => {
  const [now, future] = answer().citations;
  const groups = groupCitations([now, future, { ...now, quote: "another line", page: 36 }, now]);
  expect(groups.map((g) => [g.entry_id, g.quotes.length])).toEqual([
    ["sporting:B5.2.2", 2],
    ["sporting:B5.2.2@2027", 1],
  ]);
  expect(pagesLabel(groups[0].quotes)).toBe("pages 35 and 36");
  expect(pagesLabel(groups[1].quotes)).toBe("page 96");
});

it("anchors are valid ids and distinguish future versions", () => {
  expect(citationAnchor("m1", "Appendix C1", null)).toBe("cite-m1-Appendix-C1");
  expect(citationAnchor("m1", "B5.2.2", 2027)).toBe("cite-m1-B5.2.2-2027");
});

it("formats costs", () => {
  expect(formatCost(0.001115)).toBe("$0.0011");
  expect(formatCost(0.25)).toBe("$0.250");
  expect(formatCost(null)).toBeNull();
});

describe("points", () => {
  it("splits an answer into sentences, not at the stops inside a reference", () => {
    expect(
      sentences(
        'Five lights signal it (Art. B5.7.2 a.). See Art. B5.7.2 b. and Article C3.1. "SC" is shown! 24 hours later it ends.',
      ),
    ).toEqual([
      "Five lights signal it (Art. B5.7.2 a.).",
      "See Art. B5.7.2 b. and Article C3.1.",
      '"SC" is shown!',
      "24 hours later it ends.",
    ]);
    expect(sentences("Car No. 5 (Art. C4.1).")).toEqual(["Car No. 5 (Art. C4.1)."]);
  });

  it("lists what follows the direct answer when there is enough of it", () => {
    expect(points("724kg. Plus tyres.")).toEqual({ lead: "724kg. Plus tyres.", rest: [] });
    expect(points("724kg. Plus tyres. More in heat.")).toEqual({
      lead: "724kg.",
      rest: ["Plus tyres.", "More in heat."],
    });
  });
});

it("reads out the short answer and how many articles to find below it", () => {
  const one = answer({ answer: "At most 40 minutes (Art. B5.2.2)." });
  expect(spoken(one)).toBe(`Answer: At most 40 minutes (Art. B5.2.2). ${groupCitations(one.citations).length === 1 ? "One article is" : "2 articles are"} cited below it.`);
  const refused = answer({ refused: true, refusal_reason: "not_supported", answer: "The rules don't say who won.", citations: [] });
  expect(spoken(refused)).toBe("The regulations found don't answer this. The rules don't say who won.");
});
