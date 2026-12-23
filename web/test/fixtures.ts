import type { AskResponse, DeletedRule, StreamEvent } from "@/lib/types";

export const RAIN_HAZARD: DeletedRule = {
  article_id: "B1.5.11",
  title: "Rain Hazard",
  text: "If the Official Weather Service predicts rain, a “Rain Hazard” may be declared.",
  document: "sporting",
  issue: "Issue 09",
  page: 8,
  pdf_url: "https://www.fia.com/sporting.pdf",
  number_now: "Normal & Low Grip Condition(s)",
};

export function answer(overrides: Partial<AskResponse> = {}): AskResponse {
  return {
    question: "When is the pit lane exit opened?",
    answer:
      "Forty minutes before the formation lap (Art. B5.2.2). From 2027 each driver may complete " +
      "at least one reconnaissance lap (Art. B5.2.2, from 2027).",
    refused: false,
    refusal_reason: null,
    citations: [
      {
        article_id: "B5.2.2",
        chunk_id: "sporting:B5.2.2",
        entry_id: "sporting:B5.2.2",
        document: "sporting",
        document_title: "2026 F1 Regulations - Section B [Sporting]",
        title: "Reconnaissance Lap(s)",
        page: 35,
        applies_from: null,
        quote: "the Pit Lane exit will be opened forty (40) minutes before",
      },
      {
        article_id: "B5.2.2",
        chunk_id: "sporting:B5.2.2@2027",
        entry_id: "sporting:B5.2.2@2027",
        document: "sporting",
        document_title: "2026 F1 Regulations - Section B [Sporting]",
        title: "Reconnaissance Lap(s)",
        page: 96,
        applies_from: 2027,
        quote: "Each driver may complete a minimum of one (1) reconnaissance lap.",
      },
    ],
    cited_article_ids: ["B5.2.2"],
    read_entry_ids: ["sporting:B5.2.2", "sporting:B5.2.1", "sporting:B5.2.2@2027"],
    read: [
      {
        entry_id: "sporting:B5.2.2", article_id: "B5.2.2", title: "Reconnaissance Lap(s)", document: "sporting",
        applies_from: null, ranks: { bm25: 1, vector: 2, rrf: 1 }, scores: { bm25: 22.8, vector: 0.78, rrf: 0.22 }, added: null,
      },
      {
        entry_id: "sporting:B5.2.1", article_id: "B5.2.1", title: "Pit Lane Exit", document: "sporting",
        applies_from: null, ranks: { vector: 12, rrf: 2 }, scores: { vector: 0.71, rrf: 0.07 }, added: null,
      },
      {
        entry_id: "sporting:B5.2.2@2027", article_id: "B5.2.2", title: "Reconnaissance Lap(s)", document: "sporting",
        applies_from: 2027, ranks: {}, scores: {}, added: "other_year",
      },
    ],
    search_terms: [],
    retrieval_setup: "hybrid",
    usage: { model: "gemini-3.5-flash-lite", input_tokens: 1825, output_tokens: 227, cost_usd: 0.001115 },
    latency_ms: 3743.5,
    timings_ms: { retrieval: 40.1, generation: 3700.2, verify: 0.5 },
    standalone_question: null,
    condense_usage: null,
    trace_id: null,
    cached: false,
    ...overrides,
  };
}

export function sseBody(events: StreamEvent[]): string {
  return events.map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`).join("");
}

/** A fetch Response whose body arrives in small pieces, like a real network stream. */
export function streamResponse(body: string, pieceSize = 17, status = 200): Response {
  const bytes = new TextEncoder().encode(body);
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (let i = 0; i < bytes.length; i += pieceSize) controller.enqueue(bytes.slice(i, i + pieceSize));
      controller.close();
    },
  });
  return new Response(stream, { status, headers: { "Content-Type": "text/event-stream" } });
}

export function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
