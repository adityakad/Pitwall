import type { AskResponse, StreamEvent, Turn } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Splits a server-sent-events byte stream into events. Feed it text as it arrives; a chunk
 * may end mid-event, so incomplete text is kept until the blank line that ends the event. */
export class SSEParser {
  private buffer = "";

  push(text: string): StreamEvent[] {
    this.buffer += text.replace(/\r\n/g, "\n");
    const events: StreamEvent[] = [];
    let end: number;
    while ((end = this.buffer.indexOf("\n\n")) !== -1) {
      const block = this.buffer.slice(0, end);
      this.buffer = this.buffer.slice(end + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (data.length) events.push({ event, data: JSON.parse(data.join("\n")) } as StreamEvent);
    }
    return events;
  }
}

async function errorFrom(response: Response): Promise<ApiError> {
  let detail = `The server answered ${response.status}.`;
  try {
    const body = await response.json();
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // not JSON: keep the generic message
  }
  return new ApiError(response.status, detail);
}

/** POST /ask/stream: calls `onEvent` for each progress event and resolves with the answer. */
export async function streamAsk(
  question: string,
  history: Turn[],
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
  fresh = false, // not the answer to a question that seems to mean the same
): Promise<AskResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/ask/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history, ...(fresh && { fresh }) }),
      signal,
    });
  } catch (err) {
    if (signal?.aborted) throw err;
    throw new ApiError(0, "Couldn't reach the PitWall server. Check your connection and retry.");
  }
  if (!response.ok || !response.body) throw await errorFrom(response);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSEParser();
  for (;;) {
    const { done, value } = await reader.read();
    const events = parser.push(done ? decoder.decode() : decoder.decode(value, { stream: true }));
    for (const ev of events) {
      if (ev.event === "answer") return ev.data;
      if (ev.event === "error") throw new ApiError(ev.data.status, ev.data.detail);
      onEvent(ev);
    }
    if (done) break;
  }
  throw new ApiError(0, "The answer stream ended early. Please retry.");
}

export type Verdict = "right" | "wrong";
export type Reason = "wrong_rule" | "wrong_fact" | "incomplete" | "should_answer" | "other";

/** POST /feedback: whether an answer was right. `share` proves that PitWall gave it. */
export async function rateAnswer(
  share: string,
  verdict: Verdict,
  details: { reason?: Reason | null; note?: string } = {},
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ share, right: verdict === "right", reason: details.reason ?? null, note: details.note ?? "" }),
    });
  } catch {
    throw new ApiError(0, "That couldn't be saved. Check your connection and try again.");
  }
  if (!response.ok) throw await errorFrom(response);
}

export interface Health {
  status: string;
  records_questions?: boolean; // tracing is on: the page says so
}

/** GET /health: null until the API has its index and models loaded. */
export async function checkHealth(signal?: AbortSignal): Promise<Health | null> {
  try {
    const response = await fetch(`${API_URL}/health`, { signal, cache: "no-store" });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}
