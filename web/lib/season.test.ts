import { expect, it } from "vitest";
import { NEWEST, SEASON, changesTitle, when, yearLabel } from "./season";

it("tells rules in force from those before and after", () => {
  expect([when(null), when(2026, null, 2026), when(2026, 2026, 2026)]).toEqual(["now", "now", "now"]);
  expect([when(2027, 2027, 2026), when(2027, null, 2026)]).toEqual(["later", "later"]);
  // the same texts a year on
  expect([when(2026, 2026, 2027), when(2026, null, 2027), when(2027, 2027, 2027), when(2028, null, 2027)]).toEqual(["past", "now", "now", "later"]);
});

it("names the year of a text that isn't in force", () => {
  expect([yearLabel(2027, 2026), yearLabel(2026, 2027), yearLabel(2028, 2027)]).toEqual(["From 2027", "2026 only", "From 2028"]);
});

it("calls the page of changes by what it is", () => {
  expect(changesTitle(2026)).toBe("What changes in 2027 and after");
  expect(changesTitle(2027)).toBe("What changed in 2027, and what comes after");
  expect([NEWEST, NEWEST - 1]).toContain(SEASON);
});
