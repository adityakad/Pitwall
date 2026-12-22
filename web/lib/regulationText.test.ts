import { describe, expect, it } from "vitest";
import { type Annotations, type Piece, annotate, blocks, findQuote, isQuotedRow, referencePieces, reflow } from "./regulationText";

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

/** The text of the pieces that have something said about them. */
const texts = (pieces: Piece[], key: keyof Piece) => pieces.filter((p) => p[key] !== undefined).map((p) => p.text);
const marked = (paragraphs: string[], quote?: string) => annotate(paragraphs, { quote }).map((p) => texts(p, "quoted"));

describe("a quote", () => {
  it("is marked inside its paragraph", () => {
    const quote = "opened forty (40) minutes before the scheduled start of the formation lap";
    expect(marked(reflow(B5_2_2), quote)).toEqual([[], [], [quote]]);
  });

  it("is marked in both paragraphs it spans", () => {
    expect(marked(["first para ends here.", "second para starts here"], "ends here. second para")).toEqual([
      ["ends here."],
      ["second para"],
    ]);
  });

  it("is marked part by part where it leaves text out", () => {
    const list = ["No more than:", "a. 3 engines (ICE): an engine is all of it.", "b. 2 MGU-K units."];
    expect(marked(list, "No more than: a. 3 engines (ICE) … b. 2 MGU-K units.")).toEqual([
      ["No more than:"],
      ["a. 3 engines (ICE)"],
      ["b. 2 MGU-K units."],
    ]);
  });

  it("leaves the text alone when it isn't there", () => {
    expect(annotate(["a b c"], {})).toEqual([[{ text: "a b c" }]]);
    expect(annotate(["a b c"], { quote: "nothing like this" })).toEqual([[{ text: "a b c" }]]);
  });
});

describe("edits", () => {
  /** "[old]" for what is gone, "+new+" for what is new. */
  const show = (text: string, edits: Annotations["edits"], notes: Annotations = {}) =>
    annotate(reflow(text), { ...notes, edits }).map((p) =>
      p.map((x) => (x.removed ? `[${x.text}]` : x.added ? `+${x.text}+` : x.text)).join(""),
    );
  const before = (words: string) => words.replace(/\s/g, "").length;

  it("show old words before the new ones, wherever the PDF breaks its lines", () => {
    const edits = [{ at: before("The distance is"), added: before("290km"), removed: "305km" }];
    expect(show("The distance\nis 290km in\ntotal.", edits)).toEqual(["The distance is [305km] +290km+ in total."]);
  });

  it("mark new text across paragraphs", () => {
    const text = "One rule.\na. New item\nhere.\nb. Also new.\nc. Old item.";
    const edits = [{ at: before("One rule."), added: before("a. New item here. b. Also new."), removed: "" }];
    expect(show(text, edits)).toEqual(["One rule.", "+a. New item here.+", "+b. Also new.+", "c. Old item."]);
  });

  it("leave a sentence that is gone at the end of its paragraph", () => {
    const edits = [{ at: before("One."), added: 0, removed: "Two." }];
    expect(show("One.\nThree.", edits)).toEqual(["One. [Two.]", "Three."]);
    expect(show("One.", edits)).toEqual(["One. [Two.]"]);
  });

  it("keep a list item that is gone as an item", () => {
    const edits = [{ at: before("a. One."), added: 0, removed: "b. Two." }];
    expect(show("a. One.\nc. Three.", edits)).toEqual(["a. One.", "[b. Two.]", "c. Three."]);
    const two = [{ at: before("a. One."), added: 0, removed: "b. Two\nlines.\nc. Three." }];
    expect(show("a. One.\nd. Four.", two)).toEqual(["a. One.", "[b. Two lines.]", "[c. Three.]", "d. Four."]);
    const swapped = [{ at: 0, added: before("New"), removed: "Old:\na. One\nitem." }];
    expect(show("New rule.", swapped)).toEqual(["[Old:\na. One item.] +New+ rule."]);
  });

  it("replace words at the start of a paragraph in place", () => {
    const edits = [{ at: before("One."), added: before("Second"), removed: "Next" }];
    expect(show("One.\nSecond rule.", edits)).toEqual(["One.", "[Next] +Second+ rule."]);
    expect(show("New rule.", [{ at: 0, added: 0, removed: "Old:" }])).toEqual(["[Old:] New rule."]);
  });

  it("are placed after a table by what comes before it", () => {
    const [, , after] = blocks("Intro.\n| A | B |\n|---|---|\n| 1 | 2 |\nThe new end.");
    const at = before("Intro.|A|B||---|---||1|2|The");
    expect(after.kind === "text" && annotate(reflow(after.text), { edits: [{ at, added: 3, removed: "" }] }, after.start)).toEqual([
      [{ text: "The " }, { text: "new", added: true }, { text: " end." }],
    ]);
  });
});

describe("terms and links", () => {
  const terms = [
    { entry_id: "sporting:Appendix B1:pit-lane", forms: ["Pit Lane", "Pit Lanes"], text: "…" },
    { entry_id: "technical:Appendix C1:engine", forms: ["Engine", "ICE"], text: "…" },
  ];

  it("explain the first use of a term in each paragraph", () => {
    const [one, two] = annotate(["The Pit Lane and the Pit Lane-side ICE; the Pit Lane.", "Pit Lanes."], { terms });
    expect(one.filter((p) => p.term !== undefined)).toEqual([
      { text: "Pit Lane", term: 0 },
      { text: "ICE", term: 1 },
    ]);
    expect(texts(two, "term")).toEqual(["Pit Lanes"]);
  });

  it("link the articles a text names, and only those", () => {
    const references = { "B5.2": "/b52", "B5.2.1": "/b521", "Appendix C4": "/c4" };
    const pieces = referencePieces("See B5.2.1a, B5.2. or Appendix C4, not B5.21, B5.2.10 or AB5.2.", references);
    expect(pieces.filter((p) => p.href)).toEqual([
      { text: "B5.2.1", href: "/b521" },
      { text: "B5.2", href: "/b52" },
      { text: "Appendix C4", href: "/c4" },
    ]);
  });

  it("combine with quotes and edits without losing text", () => {
    const text = "The Pit Lane exit opens as in Article B5.2.1 forty minutes before the start.";
    const pieces = annotate([text], {
      terms,
      references: { "B5.2.1": "/x" },
      quote: "exit opens as in Article B5.2.1 forty",
      edits: [{ at: "ThePit".length, added: "Lane".length, removed: "" }],
    })[0];
    expect(pieces.map((p) => p.text).join("")).toBe(text);
    expect(pieces).toContainEqual({ text: "Lane", term: 0, added: true });
    expect(pieces).toContainEqual({ text: "B5.2.1", href: "/x", quoted: true });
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
    { start: 0, kind: "text", text: "Sets for each driver:" },
    {
      start: 18,
      kind: "table",
      table: {
        heading: ["Tyre", "Normal", "Sprint"],
        rows: [["Hard", "2", ""], ["Soft", "8", "6"]],
        rowEnds: [60, 70],
      },
    },
    { start: 70, kind: "text", text: "Unused sets go back." },
  ]);
  expect(blocks("No table here.\nJust text.")).toEqual([
    { start: 0, kind: "text", text: "No table here.\nJust text." },
  ]);
});

it("starts a new table at each row of column headings", () => {
  const two = "| A | B |\n|---|---|\n| 1 | 2 |\n| C | D |\n|---|---|\n| 3 | 4 |";
  expect(blocks(two).map((b) => b.kind === "table" && b.table)).toMatchObject([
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
