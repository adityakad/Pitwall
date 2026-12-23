import { expect, it } from "vitest";
import { articleNames, bests, evals, groups, percent, result, tally } from "./evals";

it("puts every question in one group, and counts the same as the last run", () => {
  const all = groups(evals.questions);
  expect(all.flatMap((g) => g.questions)).toHaveLength(evals.questions.length);
  const last = evals.runs.at(-1)!;
  expect([last.date, last.commit]).toEqual([evals.date, evals.commit]);
  // refusals are one group on the page, and counted with the wording in the history
  const outside = tally(all.find((g) => g.key === "outside")!.questions);
  const kinds = [last.rulebook, last.everyday, last.next_season, last.other_sections];
  expect(outside[0]).toBe(kinds.reduce((n, scores) => n + (scores?.refused?.[0] ?? 0), 0));
  for (const g of all.filter((g) => g.key !== "outside")) {
    const scores = last[g.key as Exclude<typeof g.key, "outside">]!;
    const cited = g.questions.filter((q) => ["right", "doubtful", "incomplete"].includes(q.outcome)).length;
    expect([cited, tally(g.questions)[1]], g.name).toEqual(scores.cited);
    const [complete, checked] = scores.complete!;
    expect(g.questions.filter((q) => q.left_out.length > 0), g.name).toHaveLength(checked - complete);
  }
});

it("doesn't count an answer as right when it leaves something out", () => {
  const incomplete = evals.questions.filter((q) => q.outcome === "incomplete");
  expect(incomplete.length).toBeGreaterThan(0);
  expect(incomplete.every((q) => q.left_out.length > 0 && result(q) === "bad")).toBe(true);
  expect(evals.questions.filter((q) => q.outcome === "right").every((q) => q.left_out.length === 0)).toBe(true);
});

it("leaves out the questions the model wasn't there for", () => {
  const [good, bad] = [evals.questions.find((q) => result(q) === "good")!, evals.questions.find((q) => result(q) === "bad")!];
  expect(tally([good, bad, { ...bad, outcome: "failed" }])).toEqual([1, 2]);
  expect(percent([28, 30])).toBe("93%");
});

it("says which season's rule a number stands for", () => {
  expect(articleNames(["B8.2.7@2027", "C4.1", "Appendix B1@2027"])).toBe("Art. B8.2.7 (2027), Art. C4.1, Appendix B1 (2027)");
});

it("marks each run that beats all before it", () => {
  expect(bests([[80, 85], null, [80, 85], [83, 85], [79, 85]])).toEqual([true, false, false, true, false]);
});
