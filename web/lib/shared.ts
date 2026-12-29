// An answer opened from a share link: GET /shared/{token} on the API (see src/pitwall/share.py).

import { API_URL, ApiError } from "./api";
import { preparedShare } from "./prepared";
import type { AskResponse, Citation, DeletedRule, RefusalReason } from "./types";

export interface SharedAnswer {
  question: string;
  answer: string;
  refused: boolean;
  refusal_reason: RefusalReason | null;
  deleted?: DeletedRule | null;
  citations: Citation[];
  answered_on: string; // YYYY-MM-DD
  outdated: boolean; // a quote is no longer in the regulations
  how?: Partial<AskResponse>; // how it was found: known for prepared answers, too long for a link
}

export const shareHref = (token: string) => `/answer/${token}`;

/** null when PitWall didn't make this link. */
export async function getShared(token: string): Promise<SharedAnswer | null> {
  const response = await fetch(`${API_URL}/shared/${encodeURIComponent(token)}`, { next: { revalidate: 3600 } });
  if (response.status === 404 || response.status === 422) return null;
  if (!response.ok) throw new ApiError(response.status, `The API answered ${response.status}.`);
  return (await response.json()) as SharedAnswer;
}

/** What a link opens: a prepared answer by its name, or the answer the link itself carries. Those
 * are signed, "text.signature", and only the API can tell that nobody changed them. */
export const openShared = (token: string): Promise<SharedAnswer | null> =>
  token.includes(".") ? getShared(token) : preparedShare(token);

/** For a link preview, which can't wait for a sleeping API: null after `wait` ms, and the preview
 * says only that it is something from PitWall. */
export async function soon<T>(work: Promise<T | null>, wait = 4000): Promise<T | null> {
  let timer: ReturnType<typeof setTimeout>;
  const late = new Promise<null>((resolve) => {
    timer = setTimeout(resolve, wait, null);
  });
  return Promise.race([work.catch(() => null), late]).finally(() => clearTimeout(timer));
}

export const openSoon = (token: string, wait?: number): Promise<SharedAnswer | null> => soon(openShared(token), wait);

/** The shape the chat shows answers in. */
export function asResponse({ how, ...shared }: SharedAnswer): AskResponse {
  return {
    ...shared,
    cited_article_ids: [...new Set(shared.citations.map((c) => c.article_id))],
    retrieval_setup: "",
    usage: null,
    latency_ms: null,
    timings_ms: {},
    standalone_question: null,
    condense_usage: null,
    trace_id: null,
    cached: false,
    ...how,
  };
}
