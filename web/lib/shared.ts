// An answer opened from a share link: GET /shared/{token} on the API (see src/pitwall/share.py).

import { API_URL, ApiError } from "./api";
import type { AskResponse, Citation, RefusalReason } from "./types";

export interface SharedAnswer {
  question: string;
  answer: string;
  refused: boolean;
  refusal_reason: RefusalReason | null;
  citations: Citation[];
  answered_on: string; // YYYY-MM-DD
  outdated: boolean; // a quote is no longer in the regulations
}

export const shareHref = (token: string) => `/answer/${token}`;

/** null when PitWall didn't make this link. */
export async function getShared(token: string): Promise<SharedAnswer | null> {
  const response = await fetch(`${API_URL}/shared/${encodeURIComponent(token)}`, { next: { revalidate: 3600 } });
  if (response.status === 404 || response.status === 422) return null;
  if (!response.ok) throw new ApiError(response.status, `The API answered ${response.status}.`);
  return (await response.json()) as SharedAnswer;
}

/** The shape the chat shows answers in. */
export function asResponse(shared: SharedAnswer): AskResponse {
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
  };
}
