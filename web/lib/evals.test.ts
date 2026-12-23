import { expect, it } from "vitest";
import { bests, evals, groups, percent, result, tally } from "./evals";

it("puts every question in one group, and counts the same as the last run", () => {
  const all = groups(evals.questions);
  expect(all.flatMap((g) => g.questions)).toHaveLength(evals.questions.length);
  const last = evals.runs.at(-1)!;
  expect([last.date, last.commit]).toEqual([evals.date, evals.commit]);
  // refusals are one group on the page, and counted with the wording in the history
  const outside = tally(all[2].questions);
  expect(outside[0]).toBe(last.rulebook!.refused![0] + last.everyday!.refused![0]);
  for (const g of all.slice(0, 2)) {
    const cited = g.questions.filter((q) => q.outcome === "right" || q.outcome === "doubtful").length;
    expect([cited, tally(g.questions)[1]], g.name).toEqual(last[g.key as "rulebook" | "everyday"]!.cited);
  }
});

it("leaves out the questions the model wasn't there for", () => {
  const [good, bad] = [evals.questions.find((q) => result(q) === "good")!, evals.questions.find((q) => result(q) === "bad")!];
  expect(tally([good, bad, { ...bad, outcome: "failed" }])).toEqual([1, 2]);
  expect(percent([28, 30])).toBe("93%");
});

it("marks each run that beats all before it", () => {
  expect(bests([[80, 85], null, [80, 85], [83, 85], [79, 85]])).toEqual([true, false, false, true, false]);
});
