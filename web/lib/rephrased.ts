// Pairs of questions, with how similar their embeddings are (built by `make eval-rephrased`).
// Laid out as two heaps of dots along that similarity: those that ask the same above the line,
// those that only look alike below it.

import data from "@/data/rephrased.json";

export interface Dot {
  a: string;
  b: string;
  similarity: number;
  same: boolean; // they ask the same thing
  column: number;
  row: number; // 0 is next to the line
}

export const LOWEST = 0.55;
export const STEP = 0.005;
export const COLUMNS = Math.round((1 - LOWEST) / STEP);

function heap(rows: number[][], same: boolean): Dot[] {
  const height = new Map<number, number>();
  return rows
    .map(([a, b, similarity]) => ({ a: data.questions[a], b: data.questions[b], similarity, same }))
    .sort((x, y) => x.similarity - y.similarity)
    .map((pair) => {
      const column = Math.min(COLUMNS - 1, Math.floor((pair.similarity - LOWEST) / STEP + 1e-6));
      const row = height.get(column) ?? 0;
      height.set(column, row + 1);
      return { ...pair, column, row };
    });
}

export const same = heap(data.same, true);
export const different = heap(data.different, false);
export const byWords = { recognised: data.words.recognised, mixedUp: data.words.mixed_up };

/** What counting every pair above a similarity as the same would do. */
export function above(limit: number) {
  const over = (dots: Dot[]) => dots.filter((d) => d.similarity >= limit);
  const mixedUp = over(different);
  return { recognised: over(same).length, mixedUp: mixedUp.length, worst: mixedUp.at(-1) };
}
