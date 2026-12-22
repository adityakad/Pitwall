import type { AskResponse, StreamEvent } from "@/lib/types";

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
    retrieval_setup: "hybrid",
    usage: { model: "gemini-3.5-flash-lite", input_tokens: 1825, output_tokens: 227, cost_usd: 0.001115 },
    latency_ms: 3743.5,
    timings_ms: {},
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
