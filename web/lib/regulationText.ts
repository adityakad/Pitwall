// Display regulation text: undo the PDF's line wrapping, and find in it what a reader should see:
// a quoted passage, what changed since the season before, defined terms, links to other articles.

import type { Edit, Term } from "./regulations";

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
  rowEnds: number[]; // where each row ends, counted like `Block.start`
}

/** `start` counts the characters before the block, without whitespace: a measure that holds
 * however the text is laid out. Edits use it too. */
export type Block = { start: number } & ({ kind: "text"; text: string } | { kind: "table"; table: Table });

const solid = (text: string) => text.replace(/\s/g, "").length;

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
  let end = 0;
  lines.forEach((line, i) => {
    const start = end;
    end += solid(line);
    if (isRule(line)) return;
    const last = out.at(-1);
    if (!isRow(line)) {
      if (last?.kind === "text") last.text += `\n${line}`;
      else out.push({ start, kind: "text", text: line });
    } else if (isRule(lines[i + 1] ?? "")) {
      out.push({ start, kind: "table", table: { heading: cells(line), rows: [], rowEnds: [] } });
    } else if (last?.kind === "table") {
      last.table.rows.push(cells(line));
      last.table.rowEnds.push(end);
    } else {
      out.push({ start, kind: "table", table: { heading: [], rows: [cells(line)], rowEnds: [end] } });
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

/** Where a quote is in a list of paragraphs: one list of [start, end) ranges per paragraph. A quote
 * can run over several. */
export function quoteRanges(paragraphs: string[], quote: string | undefined): [number, number][][] {
  const joined = paragraphs.join("\n");
  // "…" in a quote stands for text left out: each part is found on its own
  const found = (quote ?? "")
    .split(/\s*(?:…|\.\.\.)\s*/)
    .map((part) => findQuote(joined, part))
    .filter((range) => range !== null);
  let start = 0;
  return paragraphs.map((p) => {
    const ranges = found
      .map(([from, to]): [number, number] => [Math.max(from - start, 0), Math.min(to - start, p.length)])
      .filter(([from, to]) => to > from);
    start += p.length + 1;
    return ranges;
  });
}

/** A run of text and everything there is to say about it. */
export interface Piece {
  text: string;
  quoted?: boolean;
  added?: boolean; // new since the season before
  removed?: boolean; // what the season before said here: not part of the text
  href?: string; // opens the article it names
  term?: number; // position in the list of terms
}

export interface Annotations {
  quote?: string;
  edits?: Edit[];
  terms?: Term[];
  references?: Record<string, string>; // article id -> href
}

const escaped = (words: string[]) =>
  [...words].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|");

/** Offset in `text` of the character with `count` non-space characters before it. */
function offsetAt(text: string, count: number): number {
  let seen = 0;
  for (let i = 0; i < text.length; i++) {
    if (/\s/.test(text[i])) continue;
    if (seen === count) return i;
    seen++;
  }
  return text.length;
}

/** Links to articles named in the text ("B5.14.2", "Appendix C4"). */
export function referencePieces(text: string, references: Record<string, string>): Piece[] {
  return cut(text, referenceMarks(text, references));
}

function referenceMarks(text: string, references: Record<string, string> = {}): Mark[] {
  const ids = Object.keys(references);
  if (!ids.length) return [];
  const pattern = new RegExp(`(?<![\\w.])(?:${escaped(ids)})(?!\\d|\\.\\d)`, "g");
  return [...text.matchAll(pattern)].map((m) => ({ from: m.index, to: m.index + m[0].length, href: references[m[0]] }));
}

/** The first use of each defined term in a paragraph; marking every one would be noise. */
function termMarks(text: string, terms: Term[] = []): Mark[] {
  const byForm = new Map(terms.flatMap(({ forms }, i) => forms.map((form) => [form, i] as const)));
  if (!byForm.size) return [];
  const pattern = new RegExp(`(?<![\\w-])(?:${escaped([...byForm.keys()])})(?![\\w-])`, "g");
  const seen = new Set<number>();
  return [...text.matchAll(pattern)].flatMap((m) => {
    const term = byForm.get(m[0])!;
    if (seen.has(term)) return [];
    seen.add(term);
    return [{ from: m.index, to: m.index + m[0].length, term }];
  });
}

type Mark = { from: number; to: number } & Omit<Piece, "text" | "removed">;

/** Words that are gone, and where they stood. */
interface Gone {
  at: number;
  text: string;
}

/** Cut a paragraph wherever something begins or ends. */
function cut(text: string, marks: Mark[], gone: Gone[] = []): Piece[] {
  const edges = [0, text.length, ...marks.flatMap((m) => [m.from, m.to]), ...gone.map((g) => g.at)];
  const at = [...new Set(edges)].sort((a, b) => a - b);
  return at.flatMap((from, i) => {
    const space = { text: " " };
    const old = gone
      .filter((g) => g.at === from)
      .flatMap((g): Piece[] => {
        const piece = { text: reflow(g.text).join("\n"), removed: true }; // list items stay on lines
        return from === text.length ? [space, piece] : [piece, space];
      });
    const to = at[i + 1];
    if (to === undefined) return old;
    const piece: Piece = { text: text.slice(from, to) };
    for (const { from: a, to: b, ...what } of marks) if (a <= from && to <= b) Object.assign(piece, what);
    return [...old, piece];
  });
}

/** Paragraphs cut into pieces that say what is quoted, new, gone, defined or linked. `start` is the
 * block's, so edits land in the right place. */
export function annotate(paragraphs: string[], notes: Annotations, start = 0): Piece[][] {
  const quoted = quoteRanges(paragraphs, notes.quote);
  let end = start;
  return paragraphs.flatMap((text, i) => {
    const first = end;
    end += solid(text);
    const links = referenceMarks(text, notes.references);
    const marks: Mark[] = [
      ...quoted[i].map(([from, to]) => ({ from, to, quoted: true })),
      ...links,
      ...termMarks(text, notes.terms).filter((t) => links.every((l) => t.to <= l.from || t.from >= l.to)),
    ];
    const gone: Gone[] = [];
    const items: Piece[][] = [];
    for (const { at, added, removed } of notes.edits ?? []) {
      if (added && at < end && at + added > first) {
        const from = offsetAt(text, Math.max(0, at - first));
        const to = Math.min(text.length, offsetAt(text, at + added - first - 1) + 1);
        marks.push({ from, to, added: true });
      }
      // Between two paragraphs, words that were replaced go before the new ones; words that are
      // just gone stay where they were, at the end of the first.
      const here = added || (i === 0 && at === first) ? at >= first && at < end : at > first && at <= end;
      if (!removed || !here) continue;
      if (at === end && ITEM_START.test(removed)) items.push(...reflow(removed).map((text) => [{ text, removed: true }]));
      else gone.push({ at: at === end ? text.length : offsetAt(text, at - first), text: removed });
    }
    return [cut(text, marks, gone), ...items]; // a list item that is gone is still an item
  });
}
