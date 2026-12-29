import type { Ruling } from "@/lib/legal/types";
import type { Citation } from "@/lib/types";

const cite = (quote: string): Citation => ({
  article_id: "B1.6.3",
  chunk_id: "sporting:B1.6.3",
  entry_id: "sporting:B1.6.3",
  document: "sporting",
  document_title: "2026 F1 Regulations - Section B [Sporting]",
  title: "Pit Lane Driving",
  page: 11,
  applies_from: null,
  quote,
});

export function ruling(overrides: Partial<Ruling> = {}): Ruling {
  return {
    incident: "A car is let go into the path of another one.",
    season: 2026,
    outcome: "against",
    reason: "A team may only let a car go when that endangers nobody (Art. B1.6.3).",
    when: "not_said",
    rules: [cite("Cars must not be released in a way that could endanger another driver.")],
    penalties: [
      {
        applies: "in the race or sprint",
        kinds: ["drive_through", "stop_and_go"],
        citation: cite("a Drive-Through Penalty or a Stop-and-Go Penalty may be imposed on the driver concerned"),
      },
    ],
    general: [],
    discretion: { ...cite("Unless it is clear to the stewards that a driver was wholly or predominantly to blame"), article_id: "B1.9.3" },
    open: [{ question: "When did it happen?", answers: ["It was in qualifying.", "It was in the race."] }],
    read: [],
    searches: [],
    dropped_quotes: [],
    usage: null,
    latency_ms: 2100,
    timings_ms: {},
    trace_id: null,
    cached: false,
    prepared_on: null,
    share: "abc.def",
    ...overrides,
  };
}
