// Find article references in an answer ("(Art. B5.2.2)", "(Art. B5.2.2, 2027 version)") so they
// can link to their citation cards.

import { sectionName } from "./sections";
import type { AskResponse, Citation } from "./types";

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "article"; text: string; articleId: string; year: number | null };

// The model sometimes adds the clause: "Art. B1.6.2.b.i" and "Art. B8.2.2 f." link to the whole
// article. A year names which version is meant: "2027 version", "from 2027", "in 2027".
const REFERENCE =
  /\bArt(?:icle)?s?\.?\s+((?:Appendix\s+)?[A-F]\d+(?:\.\d+)*)(?:\.?[a-z]\b\.?|\.[a-z]{1,4}\b|\s[a-z]\b\.?(?:\s?[ivx]{1,4}\b\.?)?(?=[,;)]))*(?:,\s*(?:from\s+|in\s+)?(\d{4})(?:\s+version)?)?/g;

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

// a full stop after one of these doesn't end a sentence
const SHORTENED = /(?:^|[\s(])(?:Arts?|No|Nos|approx|incl|max|min|vs)\.$/;

/** "Forty minutes (Art. B5.2.2). From 2027 ..." -> its sentences. */
export function sentences(answer: string): string[] {
  const out: string[] = [];
  let start = 0;
  for (const match of answer.matchAll(/[.!?][”")]*\s+(?=[“"(]?[A-Z0-9])/g)) {
    const end = match.index + match[0].trimEnd().length;
    if (SHORTENED.test(answer.slice(start, end))) continue;
    out.push(answer.slice(start, end));
    start = match.index + match[0].length;
  }
  if (start < answer.length) out.push(answer.slice(start).trimEnd());
  return out;
}

/** The direct answer, and the points that follow it when there are enough to list. */
export function points(answer: string): { lead: string; rest: string[] } {
  const [lead, ...rest] = sentences(answer);
  return rest.length < 2 ? { lead: answer, rest: [] } : { lead, rest };
}

/** DOM id of a citation card, shared by the reference link and the card. */
export function citationAnchor(messageId: string, articleId: string, year: number | null) {
  const slug = `${articleId}${year ? `-${year}` : ""}`.replace(/[^A-Za-z0-9.-]+/g, "-");
  return `cite-${messageId}-${slug}`;
}

/** One card per article version, with all its quotes in the order they were cited. */
export interface CitedArticle extends Omit<Citation, "quote" | "page" | "chunk_id" | "table_heading"> {
  quotes: Quote[];
}

export interface Quote {
  text: string;
  page: number;
  heading?: string[] | null; // column names, when the quote is a table row
}

export function groupCitations(citations: Citation[]): CitedArticle[] {
  const groups = new Map<string, CitedArticle>();
  for (const { quote, page, table_heading: heading, chunk_id: _, ...article } of citations) {
    const group = groups.get(article.entry_id) ?? { ...article, quotes: [] };
    if (!group.quotes.some((q) => q.text === quote)) group.quotes.push({ text: quote, page, heading });
    groups.set(article.entry_id, group);
  }
  return [...groups.values()];
}

/** The card a reference points at: the version it names, or else the current rule's card, or
 * whichever version of the article was cited. */
export function referencedCard(
  articles: CitedArticle[],
  articleId: string,
  year: number | null,
): CitedArticle | undefined {
  const versions = articles.filter((a) => a.article_id === articleId);
  return (
    versions.find((a) => a.applies_from === year) ??
    versions.find((a) => year && a.again_from === year) ??
    versions.find((a) => a.applies_from === null) ??
    versions[0]
  );
}

/** "page 35", "pages 35 and 36" */
export function pagesLabel(quotes: { page: number }[]): string {
  const pages = [...new Set(quotes.map((q) => q.page))].sort((a, b) => a - b);
  if (pages.length === 1) return `page ${pages[0]}`;
  return `pages ${pages.slice(0, -1).join(", ")} and ${pages.at(-1)}`;
}

/** "2027 Technical Regulations": the rulebook a quote is printed in. */
export function rulebookLabel({ document, document_title }: Pick<Citation, "document" | "document_title">): string {
  const season = /^20\d\d\b/.exec(document_title)?.[0];
  return [season, sectionName(document)].filter(Boolean).join(" ");
}

export const REFUSAL_LABELS: Record<string, string> = {
  no_relevant_text: "Nothing relevant found in the regulations",
  not_supported: "The regulations found don't answer this",
  unverified_citations: "No quote could be verified against the regulations",
  deleted_rule: "No longer a rule",
};

/** What a screen reader says when an answer arrives: the short answer, and what is there to read. */
export function spoken(response: AskResponse): string {
  const { lead } = points(response.answer);
  if (response.refused) return `${REFUSAL_LABELS[response.refusal_reason ?? ""] ?? "No answer"}. ${lead}`;
  const cited = groupCitations(response.citations).length;
  return `Answer: ${lead} ${cited === 1 ? "One article is" : `${cited} articles are`} cited below it.`;
}

export function formatCost(usd: number | null | undefined): string | null {
  if (usd == null) return null;
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(3)}`;
}

/** "2026-12-22" -> "22 December 2026" */
export function formatDay(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

export function formatSeconds(ms: number | null | undefined): string | null {
  return ms == null ? null : `${(ms / 1000).toFixed(1)} s`;
}
