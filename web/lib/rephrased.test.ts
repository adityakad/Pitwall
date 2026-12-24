import { expect, it } from "vitest";
import { COLUMNS, above, byWords, different, same } from "./rephrased";

it("gives every pair a place of its own", () => {
  for (const heap of [same, different]) {
    expect(new Set(heap.map((d) => `${d.column}:${d.row}`)).size).toBe(heap.length);
    expect(heap.every((d) => d.column >= 0 && d.column < COLUMNS)).toBe(true);
  }
});

it("has no similarity that does as well as the words", () => {
  for (let limit = 0.55; limit <= 1; limit += 0.01) {
    const cut = above(limit);
    expect(cut.recognised >= byWords.recognised && cut.mixedUp <= byWords.mixedUp).toBe(false);
  }
  expect(byWords.mixedUp).toBe(0);
  expect(above(0.55).mixedUp).toBe(different.length);
  expect(above(0.9).worst!.similarity).toBe(different.at(-1)!.similarity);
});
