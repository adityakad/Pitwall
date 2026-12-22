// Find article references in an answer ("(Art. B5.2.2)", "(Art. B5.2.2, from 2027)") so they
// can link to their citation cards.

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "article"; text: string; articleId: string; year: number | null };

const REFERENCE =
  /\bArt(?:icle)?s?\.?\s+((?:Appendix\s+)?[BC]\d+(?:\.\d+)*)(?:,\s*from\s+(\d{4}))?/g;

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
