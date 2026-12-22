// Find article references in an answer ("(Art. B5.2.2)", "(Art. B5.2.2, from 2027)") so they
// can link to their citation cards.

import type { Citation } from "./types";

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "article"; text: string; articleId: string; year: number | null };

// The model sometimes adds the clause: "Art. B1.6.2.b.i" links to B1.6.2 as a whole.
const REFERENCE =
  /\bArt(?:icle)?s?\.?\s+((?:Appendix\s+)?[BC]\d+(?:\.\d+)*)(?:\.[a-z]{1,4}\b)*(?:,\s*from\s+(\d{4}))?/g;

export function segments(answer: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const match of answer.matchAll(REFERENCE)) {
    const start = match.index ?? 0;
    if (start > last) out.push({ kind: "text", text: answer.slice(last, start) });
    out.push({
      kind: "article",
      text: match[0],
      articleId: match[1].replace(/\s+/g, " "),
      year: match[2] ? Number(match[2]) : null,
    });
    last = start + match[0].length;
  }
  if (last < answer.length) out.push({ kind: "text", text: answer.slice(last) });
  return out;
}

/** DOM id of a citation card, shared by the reference link and the card. */
export function citationAnchor(messageId: string, articleId: string, year: number | null) {
  const slug = `${articleId}${year ? `-${year}` : ""}`.replace(/[^A-Za-z0-9.-]+/g, "-");
  return `cite-${messageId}-${slug}`;
}

/** One card per article version, with all its quotes in the order they were cited. */
export interface CitedArticle extends Omit<Citation, "quote" | "page" | "chunk_id"> {
  quotes: { text: string; page: number }[];
}

export function groupCitations(citations: Citation[]): CitedArticle[] {
  const groups = new Map<string, CitedArticle>();
  for (const { quote, page, chunk_id: _, ...article } of citations) {
    const group = groups.get(article.entry_id) ?? { ...article, quotes: [] };
    if (!group.quotes.some((q) => q.text === quote)) group.quotes.push({ text: quote, page });
    groups.set(article.entry_id, group);
  }
  return [...groups.values()];
}

/** "page 35", "pages 35 and 36" */
export function pagesLabel(quotes: { page: number }[]): string {
  const pages = [...new Set(quotes.map((q) => q.page))].sort((a, b) => a - b);
  if (pages.length === 1) return `page ${pages[0]}`;
  return `pages ${pages.slice(0, -1).join(", ")} and ${pages.at(-1)}`;
}

export function documentLabel(document: string): string {
  if (document === "sporting") return "Sporting Regulations";
  if (document === "technical") return "Technical Regulations";
  return document;
}

export const REFUSAL_LABELS: Record<string, string> = {
  no_relevant_text: "Nothing relevant found in the regulations",
  not_supported: "The regulations found don't answer this",
  unverified_citations: "No quote could be verified against the regulations",
};

export function formatCost(usd: number | null | undefined): string | null {
  if (usd == null) return null;
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(3)}`;
}

export function formatSeconds(ms: number | null | undefined): string | null {
  return ms == null ? null : `${(ms / 1000).toFixed(1)} s`;
}
