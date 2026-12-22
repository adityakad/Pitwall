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
      paragraphs[paragraphs.length - 1] = `${last} ${line}`;
    } else {
      paragraphs.push(line);
    }
  }
  return paragraphs;
}

function fold(ch: string): string {
  if ("\u2018\u2019\u201a\u2032".includes(ch)) return "'";
  if ("\u201c\u201d\u201e\u2033".includes(ch)) return '"';
  if ("\u2013\u2014".includes(ch)) return "-";
  return ch.toLowerCase();
}

/** Where `quote` appears in `text`, ignoring case, whitespace and typographic quotes (the same
 * leniency as the API's quote check). Returns [start, end) offsets into `text`, or null. */
export function findQuote(text: string, quote: string): [number, number] | null {
  const norm: string[] = [];
  const origin: number[] = []; // index in `text` of each normalised character
  let space = true;
  for (let i = 0; i < text.length; i++) {
    if (/\s/.test(text[i])) {
      if (!space) {
        norm.push(" ");
        origin.push(i);
      }
      space = true;
    } else {
      norm.push(fold(text[i]));
      origin.push(i);
      space = false;
    }
  }
  const needle = quote.split("").map(fold).join("").replace(/\s+/g, " ").trim();
  if (needle.length < 8) return null;
  const at = norm.join("").indexOf(needle);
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
  const range = quote ? findQuote(joined, quote) : null;
  let offset = 0;
  return paragraphs.map((p) => {
    const start = offset;
    const end = offset + p.length;
    offset = end + 1;
    if (!range || range[1] <= start || range[0] >= end) return [{ text: p, marked: false }];
    const a = Math.max(range[0], start) - start;
    const b = Math.min(range[1], end) - start;
    return [
      { text: p.slice(0, a), marked: false },
      { text: p.slice(a, b), marked: true },
      { text: p.slice(b), marked: false },
    ].filter((piece) => piece.text);
  });
}
