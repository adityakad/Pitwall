import { describe, expect, it } from "vitest";
import { COLS, ROWS, letterDots, lettering, letters, painter, turn } from "./matrix";

const art = (text: string, size: 1 | 2 | 3 = 1) => {
  const { width, height, on } = letters(text, size);
  return Array.from({ length: height }, (_, y) => Array.from({ length: width }, (_, x) => (on[y * width + x] ? "#" : ".")).join(""));
};

describe("letters of dots", () => {
  it("draws them five wide and seven high", () => {
    expect(art("T")).toEqual(["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."]);
    expect(art("AB")[0]).toBe(".###..####.");
  });

  it("has every letter and number, and leaves a gap for what it doesn't know", () => {
    for (const letter of "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:;!?'\"-/()&+%·_") {
      expect(letters(letter, 1).on.some(Boolean), letter).toBe(true);
    }
    expect(letters("☃", 1).on.some(Boolean)).toBe(false);
    expect(lettering("Parc fermé’s “rule” – 5–10")).toBe("PARC FERME'S \"RULE\" - 5-10");
  });

  it("only adds dots when it enlarges, so that a D doesn't become an O", () => {
    for (const size of [2, 3] as const) {
      const [small, large] = [letters("D", 1), letters("D", size)];
      small.on.forEach((on, i) => {
        const [x, y] = [i % small.width, Math.floor(i / small.width)];
        if (on) expect(large.on[y * size * large.width + x * size]).toBe(1);
      });
      expect(art("D", size)).not.toEqual(art("O", size));
      expect(large.on.filter(Boolean).length).toBeGreaterThan(small.on.filter(Boolean).length * size * size); // stairs filled in
    }
  });
});

describe("the panel", () => {
  const lit = (dots: Uint8Array, cols = COLS) => [...dots].flatMap((on, i) => (on ? [[i % cols, Math.floor(i / cols)]] : []));

  it("puts the words in the middle", () => {
    const at = lit(letterDots({ flag: "red", lines: [{ text: "Legal", size: 3 }] }));
    const [xs, ys] = [at.map(([x]) => x), at.map(([, y]) => y)];
    expect(Math.min(...xs) + Math.max(...xs)).toBeCloseTo(COLS - 1, -0.5);
    expect(Math.min(...ys) + Math.max(...ys)).toBeCloseTo(ROWS - 1, -0.5);
  });

  it("keeps the last lines of what is being written", () => {
    const lines = ["one", "two", "three", "four", "five", "six"].map((text) => ({ text, size: 1 as const }));
    const written = letterDots({ flag: "none", align: "left", lines });
    expect(written).toEqual(letterDots({ flag: "none", align: "left", lines: lines.slice(-4) }));
    expect(letterDots({ flag: "none", align: "left", lines }, { cols: COLS, rows: 62 }).filter(Boolean).length).toBeGreaterThan(written.filter(Boolean).length);
  });

  it("shows the flag's colour around the letters, and moves", () => {
    const paint = painter({ flag: "green", lines: [{ text: "Legal", size: 3 }] });
    const [now, later] = [paint(0.5), paint(1.5)];
    const sum = (c: number) => now.reduce((total, v, i) => total + (i % 4 === c ? v : 0), 0);
    expect(sum(1)).toBeGreaterThan(sum(0) * 1.4);
    expect(now).not.toEqual(later);
    const plain = painter({ flag: "none", lines: [{ text: "Noted", size: 3 }] });
    expect(plain(0.5)).toEqual(plain(1.5)); // no flag, nothing moves
  });

  it("changes from one board to the next within its time", () => {
    const turns = Array.from({ length: COLS * ROWS }, (_, i) => turn(i));
    expect(Math.min(...turns)).toBeGreaterThanOrEqual(0);
    expect(Math.max(...turns)).toBeLessThanOrEqual(1);
  });
});
