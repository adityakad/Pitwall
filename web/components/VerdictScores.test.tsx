import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import scores from "@/data/incident-scores.json";
import { VerdictScores, fault } from "./VerdictScores";

const miss = { incident: "Something.", outcome: "against", expected: ["against"], articles: ["B1.1.1"], rule: true, penalty: true };

it("says what was wrong with a verdict", () => {
  expect(fault({ ...miss, expected: ["allowed", "depends"] })).toBe("PitWall said: not legal. Right would be: legal or it depends.");
  expect(fault({ ...miss, rule: false, penalty: false })).toBe("PitWall said: not legal, which is right, but not the rule and the penalty.");
  expect(fault({ ...miss, outcome: null })).toBe("No verdict came back.");
});

it("shows the count and every miss", () => {
  render(<VerdictScores />);
  const { n, right, wrong } = scores.unseen;
  expect(screen.getByRole("heading", { level: 2 }).textContent).toBe(`Verdicts: right ${right} times out of ${n}`);
  expect(right + wrong.length).toBe(n);
  for (const { incident } of wrong) expect(screen.getByText(incident)).toBeTruthy();
});
