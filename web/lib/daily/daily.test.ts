import { beforeEach, describe, expect, it, vi } from "vitest";
import daily from "@/data/daily.json";
import { addDays, isOpen, lastWeek, loadResults, longDay, readable, saveResult, tally, today, untilNext } from "./days";
import { DEPTH, lettersFrom } from "./letters";
import { FIRST, QUESTIONS, articleOf, questionOf } from "./questions";
import { SEASON } from "../season";
import { along, rail } from "./swarm";

describe("the calendar", () => {
  it("changes the question at midnight UTC, for everyone at once", () => {
    const late = Date.UTC(2026, 11, 24, 23, 59, 30);
    expect(today(late)).toBe("2026-12-24");
    expect(today(late + 30_000)).toBe("2026-12-25");
    expect(untilNext(late)).toBe("1 min");
    expect(untilNext(Date.UTC(2026, 11, 24, 16, 48))).toBe("7 h 12 min");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(longDay("2026-12-24")).toBe("Thursday 24 December");
  });

  it("opens the days from the first question up to today, and nothing else", () => {
    const open = (day: string) => isOpen(day, "2026-12-18", "2026-12-24");
    expect(["2026-12-18", "2026-12-24"].map(open)).toEqual([true, true]);
    for (const day of ["2026-12-17", "2026-12-25", "2026-12-32", "2027-02-30", "today", "", "2026-12-20T00:00"]) {
      expect(open(day), day).toBe(false);
    }
  });

  it("shows a week, but no days before the first question", () => {
    expect(lastWeek("2026-12-18", "2026-12-24")).toHaveLength(7);
    expect(lastWeek("2026-12-18", "2027-03-01")[0]).toBe("2027-02-23");
    expect(lastWeek("2026-12-18", "2026-12-19")).toEqual(["2026-12-18", "2026-12-19"]);
  });
});

describe("the questions", () => {
  it("come one a day, and start again after the last", () => {
    expect(questionOf(FIRST)).toBe(QUESTIONS[0]);
    expect(questionOf(addDays(FIRST, 1))).toBe(QUESTIONS[1]);
    expect(questionOf(addDays(FIRST, QUESTIONS.length))).toBe(QUESTIONS[0]);
  });

  it("each have three different choices, one of them right, and a word the points can spell", () => {
    expect(new Set(QUESTIONS.map((q) => q.id)).size).toBe(QUESTIONS.length);
    for (const q of QUESTIONS) {
      expect(new Set(q.choices).size, q.id).toBe(3);
      expect([0, 1, 2], q.id).toContain(q.right);
      expect(q.word.length, q.id).toBeLessThanOrEqual(9);
      expect(q.question, q.id).toMatch(/\?$/);
      expect(q.why, q.id).toMatch(/[.]$/);
    }
    // no place in the list is a good guess
    for (const place of [0, 1, 2]) {
      const share = QUESTIONS.filter((q) => q.right === place).length / QUESTIONS.length;
      expect(share).toBeGreaterThan(0.25);
      expect(share).toBeLessThan(0.42);
    }
  });

  it("are settled by an article of the rulebook, a later season's only when they say so", () => {
    for (const q of QUESTIONS) {
      const article = articleOf(q);
      expect(article.lines, q.id).toBeGreaterThan(0);
      expect(article.name, q.id).toMatch(/^(Art\. [A-F]\d|Appendix )/);
      if (article.year) expect(q.question, q.id).toContain(String(article.year));
      else expect(q.question, q.id).not.toMatch(new RegExp(String(SEASON + 1)));
    }
    expect(articleOf(QUESTIONS.find((q) => q.entry.includes("Appendix"))!).title).toBe("Podium ceremony");
  });

  it("don't reach the browser all at once", async () => {
    // the client's part must not import the list: it would hold every answer to come
    const { readFileSync } = await import("node:fs");
    const client = readFileSync("components/DailyQuestion.tsx", "utf8");
    expect(client.match(/^import .*questions".*$/gm)).toEqual([expect.stringMatching(/^import type/)]);
    expect(daily.questions.length).toBeGreaterThan(50);
  });

  it("quote table rows and half sentences so that people can read them", () => {
    expect(readable("| 1st | 8 | | 2nd | 7 |")).toBe("1st: 8, 2nd: 7");
    expect(readable("shall be equal")).toBe("… shall be equal");
    expect(readable("Overtaking is forbidden.")).toBe("Overtaking is forbidden.");
  });
});

describe("what the visitor answered", () => {
  beforeEach(() => localStorage.clear());

  it("is kept, and the first answer of a day counts", () => {
    saveResult("2026-12-23", { pick: 1, right: true });
    saveResult("2026-12-24", { pick: 0, right: false });
    expect(saveResult("2026-12-24", { pick: 2, right: true })["2026-12-24"]).toEqual({ pick: 0, right: false });
    expect(tally(loadResults())).toEqual({ right: 1, of: 2 });
  });

  it("survives storage that is broken or closed", () => {
    for (const text of ["{", "null", '"x"', '{"2026-12-24": 3, "2026-12-23": {"pick": "1"}}']) {
      localStorage.setItem("pitwall:daily:v1", text);
      expect(loadResults(), text).toEqual({});
    }
    const closed = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("no room");
    });
    expect(tally(saveResult("2026-12-24", { pick: 1, right: true }))).toEqual({ right: 1, of: 1 });
    closed.mockRestore();
  });
});

describe("letters of points", () => {
  // a block with a hole: 40 wide, 20 high, somewhere in a larger picture
  const [width, height] = [80, 50];
  const mask = Array.from({ length: width * height }, (_, i) => {
    const [x, y] = [i % width, Math.floor(i / width)];
    const hole = x >= 30 && x < 40 && y >= 15 && y < 25;
    return x >= 15 && x < 55 && y >= 10 && y < 30 && !hole ? 255 : 0;
  });

  it("stand 1 high in the middle, with every point on the shape", () => {
    const { points, aspect } = lettersFrom(mask, width, height, 5000)!;
    expect(aspect).toBe(2);
    let [left, right, low, high] = [9, -9, 9, -9];
    for (let i = 0; i < points.length; i += 4) {
      const [x, y, z, light] = points.subarray(i, i + 4);
      [left, right, low, high] = [Math.min(left, x), Math.max(right, x), Math.min(low, y), Math.max(high, y)];
      const [column, row] = [Math.floor((x + 1) * 20 + 15), Math.floor((0.5 - y) * 20 + 10)];
      expect(mask[row * width + column]).toBe(255);
      expect(Math.abs(z)).toBeLessThanOrEqual(DEPTH / 2 + 1e-6);
      expect(light).toBeGreaterThan(0);
    }
    expect([left, right, low, high].map((v) => Math.round(v * 10) / 10)).toEqual([-1, 1, -0.5, 0.5]);
  });

  it("are nothing when nothing was drawn", () => {
    expect(lettersFrom(new Uint8Array(100), 10, 10, 50)).toBeNull();
  });
});

describe("the points on their way", () => {
  it("go to the map, wait, and come back as the answer", () => {
    const steps: [number, number][] = [[1, 1], [0.5, 1.02], [1, 2]];
    expect(along(0, steps, 0)).toEqual({ phase: 0, done: false });
    expect(along(0, steps, 0.5).phase).toBeCloseTo(0.5);
    expect(along(0, steps, 1.25).phase).toBeCloseTo(1.01);
    expect(along(0, steps, 9)).toEqual({ phase: 2, done: true });
  });

  it("line up under it, however many lines the article has", () => {
    for (const count of [1, 8, 25, 128]) {
      for (const wide of [340, 1100]) {
        const { gap, columns } = rail(count, wide, 34);
        expect(columns * gap).toBeLessThanOrEqual(wide);
        expect(Math.ceil(count / columns) * gap, `${count} in ${wide}`).toBeLessThanOrEqual(34);
      }
    }
    expect(rail(8, 1100, 34)).toEqual({ gap: 12, columns: 8 });
  });
});
