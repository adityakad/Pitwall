import { describe, expect, it } from "vitest";
import { citationAnchor, formatCost, segments } from "./answerText";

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

it("anchors are valid ids and distinguish future versions", () => {
  expect(citationAnchor("m1", "Appendix C1", null)).toBe("cite-m1-Appendix-C1");
  expect(citationAnchor("m1", "B5.2.2", 2027)).toBe("cite-m1-B5.2.2-2027");
});

it("formats costs", () => {
  expect(formatCost(0.001115)).toBe("$0.0011");
  expect(formatCost(0.25)).toBe("$0.250");
  expect(formatCost(null)).toBeNull();
});
