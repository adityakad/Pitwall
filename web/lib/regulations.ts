// Regulations browser data: GET /regulations... on the API (see src/pitwall/library.py).

import { API_URL, ApiError } from "./api";

export interface EntrySummary {
  id: string; // e.g. "sporting:B5.2.2", "sporting:B5.2.2@2027", "technical:Appendix C1:plank"
  document: string;
  article_id: string;
  title: string | null;
  page: number;
  applies_from: number | null;
  lead?: string; // the text's opening words
}

export interface Entry extends EntrySummary {
  document_title: string;
  issue: string;
  heading_path: string[];
  page_end: number;
  text: string;
  pdf_url: string | null;
  versions: EntrySummary[];
  previous: EntrySummary | null;
  next: EntrySummary | null;
}

export interface RegulationDocument {
  key: string;
  title: string;
  issue: string;
  entries: number;
  pdf_url: string | null;
}

export interface Contents {
  document: RegulationDocument;
  chapters: { heading: string; sections: { heading: string | null; entries: EntrySummary[] }[] }[];
}

export interface SearchHit {
  entry: EntrySummary;
  snippet: string;
  exact: boolean;
}

// Regulation text only changes when the API is redeployed with a new issue: cache it for an
// hour, so most page views never wait for the (sleeping) free API host.
const REVALIDATE_SECONDS = 3600;

async function get<T>(path: string): Promise<T | null> {
  const response = await fetch(`${API_URL}${path}`, { next: { revalidate: REVALIDATE_SECONDS } });
  if (response.status === 404) return null;
  if (!response.ok) throw new ApiError(response.status, `The API answered ${response.status}.`);
  return (await response.json()) as T;
}

export const getDocuments = async () => (await get<RegulationDocument[]>("/regulations")) ?? [];

export const getContents = (document: string) =>
  get<Contents>(`/regulations/${encodeURIComponent(document)}/contents`);

export const getEntry = (id: string) =>
  get<Entry>(`/regulations/entries/${encodeURIComponent(id)}`);

export async function searchRegulations(q: string, limit = 20): Promise<SearchHit[]> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  return (await get<SearchHit[]>(`/regulations/search?${params}`)) ?? [];
}

// --- URLs -------------------------------------------------------------------------------

/** "sporting:B5.2.2@2027" -> /regulations/sporting/B5.2.2@2027 (optionally highlighting a quote). */
export function entryHref(id: string, quote?: string): string {
  const split = id.indexOf(":");
  const document = id.slice(0, split);
  const rest = encodeURIComponent(id.slice(split + 1)).replace(/%40/g, "@");
  const query = quote ? `?quote=${encodeURIComponent(quote)}` : "";
  return `/regulations/${document}/${rest}${query}`;
}

/** Route params back to an entry id. Next may hand over encoded or decoded segments. */
export function entryIdFrom(document: string, article: string): string {
  let decoded = article;
  try {
    decoded = decodeURIComponent(article);
  } catch {
    // malformed escape: use as is; the API will 404
  }
  return `${document}:${decoded}`;
}

export function documentShortName(key: string): string {
  return key === "sporting" ? "Sporting" : key === "technical" ? "Technical" : key;
}

export function entryLabel(entry: EntrySummary): string {
  const id = entry.article_id.startsWith("Appendix") ? entry.article_id : `Art. ${entry.article_id}`;
  return entry.title ? `${id} · ${entry.title}` : id;
}

/** What to call an entry in a list. Clauses without their own heading inherit their section's
 * title ("General Provisions for TTCS" eight times over), so show their opening words instead. */
export function listTitle(entry: EntrySummary, sectionHeading: string | null): string {
  const inherited = !entry.title || (sectionHeading?.endsWith(entry.title) ?? false);
  if (inherited && entry.lead) return entry.lead;
  return entry.title ?? entry.article_id;
}
