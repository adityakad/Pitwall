import { expect, it } from "vitest";
import suggested from "@/data/suggested.json";
import { EXAMPLES, loadPrepared, preparedAnswer, preparedShare, questionAbout } from "./prepared";
import { PARTS } from "./scene/parts";

it("has an answer for every question the page suggests", async () => {
  const questions = [...EXAMPLES.map((e) => e.question), ...PARTS.map((p) => questionAbout(p.key))];
  expect(questions).toHaveLength(suggested.examples.length + suggested.parts.length);
  for (const question of questions) {
    const answer = await preparedAnswer(question);
    expect(answer?.question, question).toBe(question);
    expect(answer?.prepared_on, question).toMatch(/^\d{4}-\d\d-\d\d$/);
  }
});

it("knows a suggested question however it is typed, and no other", async () => {
  const [{ question }] = EXAMPLES;
  expect(await preparedAnswer(`  ${question.toUpperCase().replace("?", "")} `)).toBeTruthy();
  expect(await preparedAnswer("What is the engine’s cubic capacity")).toBeTruthy(); // a phone's apostrophe
  expect(await preparedAnswer(`${question} And in 2027?`)).toBeNull();
});

it("shares a prepared answer by its name", async () => {
  for (const [slug, answer] of await loadPrepared()) {
    expect(slug).toMatch(/^[a-z0-9-]+$/); // no dot: that is how a signed link is told apart
    expect(answer.share).toBe(slug);
    expect(await preparedShare(slug)).toMatchObject({ question: answer.question, answered_on: answer.prepared_on });
  }
  expect(await preparedShare("nonsense")).toBeNull();
});
