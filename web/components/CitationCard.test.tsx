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

it("says when a change is for one season only", () => {
  const future = answer().citations[1];
  show({ ...future, applies_until: 2027 });
  expect(screen.getByText("2027 only")).toBeTruthy();
  cleanup();
  show(future);
  expect(screen.getByText("From 2027")).toBeTruthy();
});
