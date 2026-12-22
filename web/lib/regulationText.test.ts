import { describe, expect, it } from "vitest";
import { blocks, findQuote, highlight, isQuotedRow, reflow } from "./regulationText";

const B5_2_2 = `B5.2.2 Prior to the scheduled start of the formation lap for each TTCS the Pit Lane exit will be opened and
all F1 Cars will be permitted to leave the Pit Lane to cover reconnaissance lap(s):
a. For each Sprint, the Pit Lane exit will be opened thirty (30) minutes before the scheduled start
of the formation lap and shall remain open for five (5) minutes. Each driver may complete one
(1) reconnaissance lap.
b. For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of
the formation lap and shall remain open for ten (10) minutes.`;

describe("reflow", () => {
  it("joins wrapped lines and keeps list items apart", () => {
    expect(reflow(B5_2_2)).toEqual([
      "B5.2.2 Prior to the scheduled start of the formation lap for each TTCS the Pit Lane exit will be opened and all F1 Cars will be permitted to leave the Pit Lane to cover reconnaissance lap(s):",
      "a. For each Sprint, the Pit Lane exit will be opened thirty (30) minutes before the scheduled start of the formation lap and shall remain open for five (5) minutes. Each driver may complete one (1) reconnaissance lap.",
      "b. For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of the formation lap and shall remain open for ten (10) minutes.",
    ]);
  });

  it("starts new paragraphs at numbered clauses and roman items, not at wrapped numbers", () => {
    expect(reflow("1. BRAKES\n1.1 Pads may be removed\nfor checks.\n(ii) second\nitem\nstart\n10 seconds later")).toEqual([
      "1. BRAKES",
      "1.1 Pads may be removed for checks.",
      "(ii) second item start 10 seconds later",
    ]);
  });
});

describe("findQuote", () => {
  it("matches across line breaks, case and typographic quotes", () => {
    const text = "The \u201cPit Lane\u201d exit will be\nopened forty (40) minutes before";
    const range = findQuote(text, 'the "pit lane" exit will be opened forty (40)');
    expect(range).not.toBeNull();
    expect(text.slice(...range!)).toBe("The \u201cPit Lane\u201d exit will be\nopened forty (40)");
  });

  it("returns null for missing or too-short quotes", () => {
    expect(findQuote("some text here", "not there at all")).toBeNull();
    expect(findQuote("some text here", "text")).toBeNull();
  });
});

describe("highlight", () => {
  it("marks the quote inside its paragraph", () => {
    const pieces = highlight(reflow(B5_2_2), "opened forty (40) minutes before the scheduled start of the formation lap");
    expect(pieces[0]).toEqual([{ text: expect.stringMatching(/^B5\.2\.2/), marked: false }]);
    expect(pieces[2].map((p) => p.marked)).toEqual([false, true, false]);
    expect(pieces[2][1].text).toBe("opened forty (40) minutes before the scheduled start of the formation lap");
  });

  it("marks a quote that spans two paragraphs in both", () => {
    const pieces = highlight(["first para ends here.", "second para starts here"], "ends here. second para");
    expect(pieces.map((p) => p.filter((x) => x.marked).map((x) => x.text))).toEqual([
      ["ends here."],
      ["second para"],
    ]);
  });

  it("leaves text unmarked without a match", () => {
    expect(highlight(["a b c"], undefined)).toEqual([[{ text: "a b c", marked: false }]]);
    expect(highlight(["a b c"], "nothing like this")).toEqual([[{ text: "a b c", marked: false }]]);
  });
});

const TABLE = `Sets for each driver:
| Tyre | Normal | Sprint |
|---|---|---|
| Hard | 2 | |
| Soft | 8 | 6 |
Unused sets go back.`;

it("separates tables from running text", () => {
  expect(blocks(TABLE)).toEqual([
    { kind: "text", text: "Sets for each driver:" },
    {
      kind: "table",
      table: { heading: ["Tyre", "Normal", "Sprint"], rows: [["Hard", "2", ""], ["Soft", "8", "6"]] },
    },
    { kind: "text", text: "Unused sets go back." },
  ]);
  expect(blocks("No table here.\nJust text.")).toEqual([
    { kind: "text", text: "No table here.\nJust text." },
  ]);
});

it("starts a new table at each row of column headings", () => {
  const two = "| A | B |\n|---|---|\n| 1 | 2 |\n| C | D |\n|---|---|\n| 3 | 4 |";
  expect(blocks(two).map((b) => b.kind === "table" && b.table)).toEqual([
    { heading: ["A", "B"], rows: [["1", "2"]] },
    { heading: ["C", "D"], rows: [["3", "4"]] },
  ]);
});

it("knows the row a citation quotes", () => {
  expect(isQuotedRow(["Soft", "8", "6"], "| Soft | 8 | 6 |")).toBe(true);
  expect(isQuotedRow(["Soft", "8", "6"], "| Soft | 8 | 7 |")).toBe(false);
  expect(isQuotedRow(["Soft", "8", "6"], "Soft 8 6")).toBe(false);
  expect(isQuotedRow(["Soft"], undefined)).toBe(false);
});

it("closes a compound word cut at its hyphen by the end of a line", () => {
  expect(reflow("submitted to the FIA-\nnominated laboratory")).toEqual([
    "submitted to the FIA-nominated laboratory",
  ]);
});

it("finds a quote whether or not it kept the break", () => {
  const text = "Samples go to the FIA-nominated laboratory.";
  for (const quote of ["the FIA-nominated laboratory", "the FIA-\nnominated laboratory"]) {
    const [start, end] = findQuote(text, quote) ?? [0, 0];
    expect(text.slice(start, end)).toBe("the FIA-nominated laboratory");
  }
});

it("marks each part of a quote that leaves text out", () => {
  const list = ["No more than:", "a. 3 engines (ICE): an engine is all of it.", "b. 2 MGU-K units."];
  const marked = highlight(list, "No more than: a. 3 engines (ICE) … b. 2 MGU-K units.")
    .flat()
    .filter((piece) => piece.marked)
    .map((piece) => piece.text);
  expect(marked).toEqual(["No more than:", "a. 3 engines (ICE)", "b. 2 MGU-K units."]);
  expect(highlight(list, undefined).flat().some((piece) => piece.marked)).toBe(false);
});
