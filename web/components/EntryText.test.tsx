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

const TABLE = `Sets for each driver:
| Tyre | Normal | Sprint |
|---|---|---|
| Hard | 2 | 2 |
| Soft | 8 | 6 |
Unused sets go back.`;

it("shows a table as a table and marks the cited row", () => {
  const { container } = render(<EntryText text={TABLE} quote="| Soft | 8 | 6 |" />);
  expect(screen.getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["Tyre", "Normal", "Sprint"]);
  expect(container.querySelector("tr#quote")?.textContent).toBe("Soft86");
  expect(container.querySelectorAll("tr.quoted")).toHaveLength(1);
  expect(container.textContent).not.toContain("|");
  expect(screen.queryByText(/couldn't be located/)).toBeNull();
});

it("still highlights running text around a table", () => {
  const { container } = render(<EntryText text={TABLE} quote="Unused sets go back" />);
  expect(container.querySelector("mark#quote")?.textContent).toBe("Unused sets go back");
});
