import { expect, it } from "vitest";
import { answer } from "@/test/fixtures";
import { checkResult, formatTime, ordinal, searchesIn, steps, tellsHow } from "./how";
import { loadPrepared } from "./prepared";

it("writes places and times the way people read them", () => {
  expect([1, 2, 3, 4, 11, 12, 21, 42, 93].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "21st", "42nd", "93rd"]);
  expect([0.4, 37.2, 412, 1290].map(formatTime)).toEqual(["under 1 ms", "37 ms", "0.41 s", "1.3 s"]);
});

it("lists only the steps an answer went through", () => {
  const names = (a: ReturnType<typeof answer>) => steps(a).map((s) => s.key);
  expect(names(answer())).toEqual(["retrieval", "generation", "verify"]);
  expect(names(answer({ standalone_question: "In 2027?" }))[0]).toBe("condense");
  expect(names(answer({ refused: true, refusal_reason: "not_supported", citations: [] }))).toEqual(["retrieval", "generation"]);
  expect(names(answer({ refused: true, refusal_reason: "no_relevant_text", usage: null, citations: [] }))).toEqual(["retrieval"]);
  const deleted = answer({ refused: true, refusal_reason: "deleted_rule", citations: [] });
  expect(names({ ...deleted, timings_ms: { generation: 900 } })).toEqual(["retrieval", "generation"]);
  expect(names(deleted)).toContain("verify"); // the model did answer, but no quote held
  expect(steps(answer()).at(-1)!.ms).toBe(0.5);
});

it("counts the second look as a step of its own", () => {
  const twice = answer({ second_look: ["work during a suspension"], timings_ms: { retrieval: 40, generation: 7000, wording: 900, second_look: 120 } });
  expect(steps(twice).map((s) => [s.key, s.ms])).toEqual([["retrieval", 40], ["again", 1020], ["generation", 7000], ["verify", null]]);
  expect(steps({ ...twice, timings_ms: {} })[1].ms).toBeNull();
  expect(steps(answer({ second_look: null })).map((s) => s.key)).not.toContain("again");
});

it("says what the quote check found", () => {
  const one = answer().citations.slice(0, 1);
  expect(checkResult(answer())).toBe("All 2 quotes are in the regulations, word for word.");
  expect(checkResult(answer({ citations: one, dropped_quotes: ["a", "b"], dropped_claims: ["c"] }))).toBe(
    "The quote is in the regulations, word for word. 2 other quotes weren't, and were left out. " +
      "1 sentence about a later season had no rule behind it, and was taken out.",
  );
  expect(checkResult(answer({ citations: [], refused: true }))).toMatch(/^None of the model's quotes/);
});

it("knows how every prepared answer was found, and shows only the searches that were used", async () => {
  for (const [slug, response] of await loadPrepared()) {
    expect(tellsHow(response), slug).toBe(true);
    expect(searchesIn(response.read!).map((s) => s.stage), slug).toEqual(["bm25", "vector", "rrf"]);
  }
  expect(tellsHow(answer({ read: undefined }))).toBe(false); // saved before answers said so
});
