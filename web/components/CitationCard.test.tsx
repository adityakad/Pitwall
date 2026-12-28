import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { groupCitations } from "@/lib/answerText";
import type { Citation } from "@/lib/types";
import { answer } from "@/test/fixtures";
import { CitationCard } from "./CitationCard";

afterEach(cleanup);

function show(citation: Citation) {
  const [article] = groupCitations([citation]);
  return render(<CitationCard article={article} messageId="m1" hovered={false} onHover={() => {}} />);
}

it("shows a table row with each value under its column's name", () => {
  const { container } = show({
    ...answer().citations[0],
    quote: "| Soft Specification | 8 | | 6 |",
    table_heading: ["", "Standard", "With tests", "Sprint"],
  });
  expect(container.querySelector(".quote-row strong")?.textContent).toBe("Soft Specification");
  const pairs = [...container.querySelectorAll("dl > div")].map((d) => d.textContent);
  expect(pairs).toEqual(["Standard8", "Sprint6"]); // empty cells are left out
});

it("names the rulebook a quote is from, and says when the next one repeats it", () => {
  const [now, future] = answer().citations;
  const { container } = show({ ...now, same_in: 2027 });
  expect(container.querySelector(".citation-meta")?.textContent).toMatch(/2026 Sporting Regulations, page 35.*The same in 2027/);
  cleanup();
  show({ ...future, document_title: "2027 FIA F1 Regulations - Section B [Sporting]" });
  expect(screen.getByText(/^2027 Sporting Regulations, page \d+/)).toBeTruthy();
});

it("says when a rule of the past comes back", () => {
  const [now] = answer().citations;
  show({ ...now, applies_from: 2026, applies_until: 2026, again_from: 2028 });
  expect(screen.getByText("2026, and again from 2028").className).toBe("badge future");
});

it("says when a change is for one season only", () => {
  const future = answer().citations[1];
  show({ ...future, applies_until: 2027 });
  expect(screen.getByText("2027 only")).toBeTruthy();
  cleanup();
  show(future);
  expect(screen.getByText("From 2027")).toBeTruthy();
});
