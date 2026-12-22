import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { EntryText } from "./EntryText";

const TEXT = `B5.2.2 Prior to the start the Pit Lane exit will be opened:
a. For each Sprint, thirty (30) minutes before the scheduled start
of the formation lap.
b. For each Race, forty (40) minutes before the scheduled start of
the formation lap and shall remain open for ten (10) minutes.`;

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(cleanup);

it("shows reflowed paragraphs and highlights the cited quote", () => {
  const { container } = render(
    <EntryText text={TEXT} quote="forty (40) minutes before the scheduled start of the formation lap" />,
  );
  expect(container.querySelectorAll("p")).toHaveLength(3);
  const mark = container.querySelector("mark#quote");
  expect(mark?.textContent).toBe("forty (40) minutes before the scheduled start of the formation lap");
  expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
});

it("says so when the quote isn't in the text", () => {
  render(<EntryText text={TEXT} quote="something that is not in this article" />);
  expect(screen.getByText(/couldn't be located/)).toBeTruthy();
});

it("renders without a quote", () => {
  const { container } = render(<EntryText text={TEXT} />);
  expect(container.querySelector("mark")).toBeNull();
  expect(screen.queryByText(/couldn't be located/)).toBeNull();
});
