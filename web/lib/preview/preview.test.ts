import { expect, it } from "vitest";
import { questionMark } from "./daily";
import { drawable, headline } from "./image";
import { mapPicture } from "./map";

it("draws only letters our own fonts have, so that nobody else is asked for the rest", () => {
  expect(drawable("How heavy is a car? 🏎️👍🏽")).toBe("How heavy is a car?");
  expect(drawable("Qu'est-ce que le parc fermé…")).toBe("Qu'est-ce que le parc fermé…");
  expect(drawable("最小重量是多少？")).toBeNull();
  expect(drawable("🏁")).toBeNull();
});

it("makes long questions smaller, then shorter", () => {
  expect(headline("How many?").fontSize).toBeGreaterThan(headline("How many ".repeat(12)).fontSize);
  expect(headline("How many drivers ".repeat(40)).text).toMatch(/^How.{150,200}…$/);
});

it("lights the cited articles near the centre of the map", () => {
  const view = { width: 1200, height: 630, centre: [910, 300] as [number, number], scale: 440 };
  const { svg, spots } = mapPicture(["sporting:B1.7.1", "sporting:B1.7.1", "sporting:nowhere"], view);
  expect(spots.map((s) => s.entry.id)).toEqual(["sporting:B1.7.1"]);
  expect(Math.hypot(spots[0].x - 910, spots[0].y - 300)).toBeLessThan(150);
  expect(svg.match(/#b98cff/g)).toHaveLength(2);
  expect(mapPicture([], view).spots).toEqual([]);
});

it("draws the daily question mark from its outline: a hook, a gap and a dot", () => {
  const svg = questionMark(500, 2000);
  const spots = [...svg.matchAll(/cx="([\d.]+)" cy="([\d.]+)"/g)].map((m) => [Number(m[1]), Number(m[2])]);
  expect(spots).toHaveLength(2000);
  expect(spots.every(([x, y]) => x > 20 && x < 480 && y > 20 && y < 480)).toBe(true);
  const rows = Array.from({ length: 50 }, (_, i) => spots.filter(([, y]) => y >= i * 10 && y < i * 10 + 10).length);
  const bottom = rows.findLastIndex((n) => n > 0);
  const gap = rows.slice(bottom - 18, bottom - 6);
  expect(Math.min(...gap)).toBeLessThan(Math.max(...rows) / 6); // between hook and dot
});
