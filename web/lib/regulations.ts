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
  // restored: an earlier text applies again. moved: the same words under another number.
  kind: "current" | "amended" | "new" | "restored" | "moved" | "removed";
  entry_id: string; // of a removed rule: the text that no longer applies
  edits: Edit[];
  article_id?: string; // its number that season
  merged_into?: string | null; // entry that has the text of a removed rule now
}

/** A definition the text relies on. */
export interface Term {
  entry_id: string;
  forms: string[]; // how the text writes it
  text: string;
}

/** A run of text: unchanged, or only in one of the two versions. */
export interface Words {
  text: string;
  change: "added" | "removed" | null;
}

/** An approved change: an article from the season it reads differently. */
export interface ChangedEntry {
  entry: EntrySummary;
  family: string; // the same for every version of a rule: its id now
  before: string | null; // the number it had, if that changes
  chapter: string;
  season: Season; // without its edits
  excerpts: Words[][]; // the first edits, with the words around them
  more: number; // edits left out
}

/** A well-known number that changes, with its value in every season. */
export interface Headline {
  label: string;
  limit: "at least" | "at most";
  unit: string;
  article_id: string;
  values: { year: number; value: string; entry_id: string }[];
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
  repeated?: Printed | null; // the later rulebook that has this rule word for word
  previous: EntrySummary | null;
  next: EntrySummary | null;
}

/** Where another season's rulebook prints the same words. */
export interface Printed {
  season: number;
  title: string;
  issue: string;
  page: number;
  pdf_url: string | null;
}

/** One season's rulebook, as published. */
export interface Rulebook {
  season: number;
  title: string;
  issue: string;
  entries: number;
  pdf_url: string | null;
}

export interface RegulationDocument extends Rulebook {
  key: string;
  later: Rulebook[]; // for the seasons after this one
}

export interface Contents {
  document: RegulationDocument;
  season: number;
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
// That cache outlives a deploy. Part of every address, so that a new edition of the rulebooks
// is asked for at once: change it with data/sources.json. Until the API has that edition too (its
// deploy takes minutes longer), it answers 409, and what it has instead is kept for a minute only.
const EDITION = "2026-09-21-2027-02-05";

async function get<T>(path: string): Promise<T | null> {
  const url = `${API_URL}${path}`;
  const edition = `${path.includes("?") ? "&" : "?"}edition=${EDITION}`;
  let response = await fetch(url + edition, { next: { revalidate: REVALIDATE_SECONDS } });
  if (response.status === 409) response = await fetch(url, { next: { revalidate: 60 } });
  if (response.status === 404) return null;
  if (!response.ok) throw new ApiError(response.status, `The API answered ${response.status}.`);
  return (await response.json()) as T;
}

export const getDocuments = async () => (await get<RegulationDocument[]>("/regulations")) ?? [];

/** The contents of the rulebook in force, or of a later season's. */
export const getContents = (document: string, season?: string) =>
  get<Contents>(
    `/regulations/${encodeURIComponent(document)}/contents${season ? `?season=${encodeURIComponent(season)}` : ""}`,
  );

export const getEntry = (id: string) =>
  get<Entry>(`/regulations/entries/${encodeURIComponent(id)}`);

export async function getChanges(): Promise<ChangedEntry[]> {
  const changes = await get<ChangedEntry[]>("/regulations/changes");
  // An older API doesn't know this path. Saying that nothing changes would be wrong.
  if (!changes) throw new ApiError(404, "The API has no list of changes.");
  return changes;
}

export const getChangedNumbers = async () => (await get<Headline[]>("/regulations/changes/numbers")) ?? [];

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
  const shows = (s: Season) => s.kind !== "removed"; // nothing to read in that season
  const asked = seasons.findIndex((s) => String(s.year) === wanted && s.entry_id === entry.id && shows(s));
  if (asked !== -1) return asked;
  const year = entry.applies_from;
  return year ? seasons.findLastIndex((s) => s.year <= year && shows(s)) : 0;
}

/** Where a season of an article opens. A text that comes back later needs the year in the link. */
export function seasonHref(season: Season, seasons: Season[]): string {
  const first = seasons.find((s) => s.entry_id === season.entry_id);
  return entryHref(season.entry_id) + (first === season ? "" : `?season=${season.year}`);
}

/** What a season does to the text, in a few words. */
export function seasonNote(season: Season, seasons: Season[]): string {
  if (season.kind === "current") {
    const renumbered = seasons.some((s) => s.article_id && s.article_id !== season.article_id);
    return renumbered ? `in force as ${season.article_id}` : "in force";
  }
  if (season.kind === "new") return "new article";
  if (season.kind === "removed") return "removed";
  const before = seasons[seasons.indexOf(season) - 1]?.article_id;
  const number = before && season.article_id && before !== season.article_id ? `now ${season.article_id}` : "";
  if (season.kind === "moved") return number || "same words";
  const words =
    season.kind === "restored"
      ? `${seasons.find((s) => s.entry_id === season.entry_id)?.year} text returns`
      : season.edits.length === 1
        ? "1 edit"
        : `${season.edits.length} edits`;
  return number ? `${number}, ${words}` : words;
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
