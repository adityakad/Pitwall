// Regulations browser data: GET /regulations... on the API (see src/pitwall/library.py).

import { API_URL, ApiError } from "./api";

export interface EntrySummary {
  id: string; // e.g. "sporting:B5.2.2", "sporting:B5.2.2@2027", "technical:Appendix C1:plank"
  document: string;
  article_id: string;
  title: string | null;
  page: number;
  applies_from: number | null;
  applies_until?: number | null;
  lead?: string; // the text's opening words
}

/** Where a text differs from the season before. Positions count characters without whitespace. */
export interface Edit {
  at: number;
  added: number; // characters from there on that are new
  removed: string; // what stood there before
}

/** The text of an article in force from one season on. */
export interface Season {
  year: number;
  until: number | null;
  kind: "current" | "amended" | "new" | "restored"; // restored: an earlier text applies again
  entry_id: string;
  edits: Edit[];
}

/** A definition the text relies on. */
export interface Term {
  entry_id: string;
  forms: string[]; // how the text writes it
  text: string;
}

/** An approved change: an article from the season it reads differently. */
export interface ChangedEntry {
  entry: EntrySummary;
  chapter: string;
  season: Season;
  text: string;
}

export interface Entry extends EntrySummary {
  document_title: string;
  issue: string;
  heading_path: string[];
  page_end: number;
  text: string;
  pdf_url: string | null;
  versions: EntrySummary[];
  // Optional: this app and the API deploy separately, and pages can outlive an API version.
  seasons?: Season[];
  terms?: Term[];
  references?: Record<string, string>; // article id in the text -> entry id
  same_as?: string | null; // the version this one repeats word for word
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

export async function getChanges(): Promise<ChangedEntry[]> {
  const changes = await get<ChangedEntry[]>("/regulations/changes");
  // An older API doesn't know this path. Saying that nothing changes would be wrong.
  if (!changes) throw new ApiError(404, "The API has no list of changes.");
  return changes;
}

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

/** "From 2027", or "2027 only" when a later change ends it. */
export function seasonLabel(from: number, until?: number | null): string {
  if (!until) return `From ${from}`;
  return until === from ? `${from} only` : `${from} to ${until}`;
}

/** The season to show: the one asked for if this text is in force then, else the text's own. */
export function shownSeason(entry: Entry, wanted?: string): number {
  const seasons = entry.seasons ?? [];
  const asked = seasons.findIndex((s) => String(s.year) === wanted && s.entry_id === entry.id);
  if (asked !== -1) return asked;
  const year = entry.applies_from;
  return year ? seasons.findLastIndex((s) => s.year <= year) : 0;
}

/** Where a season of an article opens. A text that comes back later needs the year in the link. */
export function seasonHref(season: Season, seasons: Season[]): string {
  const first = seasons.find((s) => s.entry_id === season.entry_id);
  return entryHref(season.entry_id) + (first === season ? "" : `?season=${season.year}`);
}

/** What a season does to the text, in two or three words. */
export function seasonNote(season: Season, seasons: Season[]): string {
  if (season.kind === "current") return "in force";
  if (season.kind === "new") return "new article";
  if (season.kind === "restored") {
    return `${seasons.find((s) => s.entry_id === season.entry_id)?.year} text returns`;
  }
  return season.edits.length === 1 ? "1 edit" : `${season.edits.length} edits`;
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
