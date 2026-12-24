import { expect, it } from "vitest";
import { caught, isRight, judgeIsRight, kinds, planted, rounds, split } from "./judge";

it("marks the mistake in the answer, and says what stood there", () => {
  for (const r of rounds) {
    if (!r.planted) continue;
    const [start, end] = r.planted;
    expect(r.answer.slice(start, end).trim()).toBe(r.answer.slice(start, end));
    expect(end).toBeGreaterThan(start);
    if (!r.was) expect(end).toBe(r.answer.length); // a claim is added at the end
  }
});

it("shows an article's number and heading apart from its text", () => {
  expect(split("C4.1", "Minimum mass", null, "C4.1 Minimum mass\nDuring the\nsessions.")).toEqual({
    article: "C4.1",
    title: "Minimum mass",
    from: null,
    paragraphs: ["During the sessions."],
  });
  const bare = split("C9.6.4", "Gear ratios", 2028, "C9.6.4 Gear ratio pairs must be steel.");
  expect([bare.title, bare.paragraphs]).toEqual(["", ["Gear ratio pairs must be steel."]]);
});

it("scores the visitor and the judge by the same rule", () => {
  const round = { id: "x", question: "?", rules: [], answer: "It is 35mm." };
  expect([isRight(round, true), isRight(round, false), judgeIsRight(round)]).toEqual([true, false, true]);
  const changed = { ...round, planted: [6, 10] as [number, number], was: "34mm.", caught: false };
  expect([isRight(changed, true), isRight(changed, false), judgeIsRight(changed)]).toEqual([false, true, false]);
});

it("counts what was caught of what was planted", () => {
  expect(caught).toBeLessThanOrEqual(planted);
  expect(kinds.every((k) => k.caught <= k.of && !/^[a-z]/.test(k.name))).toBe(true);
});
