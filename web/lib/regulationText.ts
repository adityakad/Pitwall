// Display regulation text: undo the PDF's line wrapping, and find a quoted passage in it.

// A line that starts a list item or a numbered clause begins a new paragraph.
const ITEM_START =
  /^(?:[a-z]{1,2}[.)]|[ivx]+[.)]|\((?:[a-z]|[ivx]+)\)|\d+(?:\.\d+)+\.?|\d+\.|[•▪·\-–])\s/i;

/** The PDF text keeps the page's line breaks. Join wrapped lines back into paragraphs, but keep
 * list items ("a.", "i.", "1.2") and lines after a full stop or colon on their own. */
export function reflow(text: string): string[] {
  const paragraphs: string[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const last = paragraphs.at(-1);
    if (last !== undefined && !ITEM_START.test(line) && !/[.:;]$/.test(last)) {
      // "FIA-" at the end of a line is a compound word cut at its hyphen
      const cut = /\w-$/.test(last);
      paragraphs[paragraphs.length - 1] = cut ? last + line : `${last} ${line}`;
    } else {
      paragraphs.push(line);
    }
  }
  return paragraphs;
}

export interface Table {
  heading: string[];
  rows: string[][];
}

export type Block = { kind: "text"; text: string } | { kind: "table"; table: Table };

/** "| Soft | 8 | 6 |" -> ["Soft", "8", "6"] */
export function cells(row: string): string[] {
  return row.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
}

const isRow = (line: string) => /^\|.*\|$/.test(line.trim());
const isRule = (line: string) => /^\|(?:-{3,}\|)+$/.test(line.trim());

/** Regulation text in order: running text, and tables (one row per line, a line of dashes under
 * the column headings). */
export function blocks(text: string): Block[] {
  const out: Block[] = [];
  const lines = text.split("\n");
  lines.forEach((line, i) => {
    if (isRule(line)) return;
    const last = out.at(-1);
    if (!isRow(line)) {
      if (last?.kind === "text") last.text += `\n${line}`;
      else out.push({ kind: "text", text: line });
    } else if (isRule(lines[i + 1] ?? "")) {
      out.push({ kind: "table", table: { heading: cells(line), rows: [] } });
    } else if (last?.kind === "table") {
      last.table.rows.push(cells(line));
    } else {
      out.push({ kind: "table", table: { heading: [], rows: [cells(line)] } });
    }
  });
  return out;
}

/** Is this the table row a citation quotes? */
export function isQuotedRow(row: string[], quote: string | undefined): boolean {
  return !!quote && isRow(quote) && cells(quote).join("|") === row.join("|");
}

function fold(ch: string): string {
  if ("\u2018\u2019\u201a\u2032".includes(ch)) return "'";
  if ("\u201c\u201d\u201e\u2033".includes(ch)) return '"';
  if ("\u2013\u2014".includes(ch)) return "-";
  return ch.toLowerCase();
}

/** Characters to compare, and where each one is in `text`. */
function normalise(text: string): { chars: string; origin: number[] } {
  let chars = "";
  const origin: number[] = [];
  for (let i = 0; i < text.length; i++) {
    if (/\s/.test(text[i])) {
      // no space at the start, after another space, or after a word cut at its hyphen
      const last = chars.at(-1);
      if (!last || last === " " || (last === "-" && /\w/.test(chars.at(-2) ?? ""))) continue;
      chars += " ";
    } else {
      chars += fold(text[i]);
    }
    origin.push(i);
  }
  return { chars, origin };
}

/** Where `quote` appears in `text`, ignoring case, whitespace and typographic quotes (the same
 * leniency as the API's quote check). Returns [start, end) offsets into `text`, or null. */
export function findQuote(text: string, quote: string): [number, number] | null {
  const { chars, origin } = normalise(text);
  const needle = normalise(quote).chars.trim();
  if (needle.length < 8) return null;
  const at = chars.indexOf(needle);
  if (at === -1) return null;
  return [origin[at], origin[at + needle.length - 1] + 1];
}

export interface Piece {
  text: string;
  marked: boolean;
}

/** Paragraphs split into plain and highlighted pieces for one quote, matched across paragraphs. */
export function highlight(paragraphs: string[], quote: string | undefined): Piece[][] {
  const joined = paragraphs.join("\n");
  // "…" in a quote stands for text left out: each part is marked on its own
  const ranges = (quote ?? "")
    .split(/\s*(?:…|\.\.\.)\s*/)
    .map((part) => findQuote(joined, part))
    .filter((range) => range !== null)
    .sort((x, y) => x[0] - y[0]);
  let offset = 0;
  return paragraphs.map((p) => {
    const start = offset;
    const end = offset + p.length;
    offset = end + 1;
    const pieces: Piece[] = [];
    let at = 0;
    for (const [from, to] of ranges) {
      const a = Math.max(from - start, at);
      const b = Math.min(to - start, p.length);
      if (from >= end || b <= a) continue;
      pieces.push({ text: p.slice(at, a), marked: false }, { text: p.slice(a, b), marked: true });
      at = b;
    }
    pieces.push({ text: p.slice(at), marked: false });
    return pieces.filter((piece) => piece.text);
  });
}
