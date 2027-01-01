import { readFileSync } from "node:fs";
import type { AxeResults } from "axe-core";
import { type Page } from "@playwright/test";
import { ask, expect, listening, test } from "./fixtures";

const AXE = readFileSync("node_modules/axe-core/axe.min.js", "utf8");
const PAGES = [
  "/",
  "/regulations",
  "/regulations/sporting",
  "/regulations/sporting/B5.2.2",
  "/regulations/changes",
  "/regulations/log",
  "/regulations/log/2026-sporting-09",
  "/regulations/search?q=reconnaissance",
  "/car",
  "/start",
  "/daily",
  "/was-that-legal",
  "/was-that-legal/jump-start",
  "/evals",
  "/connect",
  "/answer/halo",
  "/nowhere",
];

/** What axe finds wrong for people who use a screen reader, a keyboard, or need more contrast. */
async function faults(page: Page) {
  await page.evaluate(AXE);
  const { violations } = await page.evaluate(() => (window as unknown as { axe: { run(): Promise<AxeResults> } }).axe.run());
  return violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target} ${n.failureSummary?.split("\n")[1]?.trim()}`));
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(`in ${scheme} colours`, () => {
    test.use({ colorScheme: scheme });
    for (const path of PAGES) {
      test(`nothing is out of reach on ${path}`, async ({ page }) => {
        await page.goto(path);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible(); // loaded
        expect(await faults(page)).toEqual([]);
      });
    }

    test("nor in a conversation", async ({ page }) => {
      await page.goto("/");
      await ask(page);
      await expect(page.locator(".message.assistant .answer")).toBeVisible();
      expect(await faults(page)).toEqual([]);
    });
  });
}

test("nothing has to be scrolled sideways on the narrowest phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  const wide: string[] = [];
  for (const path of PAGES) {
    await page.goto(path);
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    if (width > 320) wide.push(`${path} is ${width}px wide`);
  }
  expect(wide).toEqual([]);
});

test("the first press of Tab offers to skip the menu", async ({ page }) => {
  for (const path of ["/", "/regulations/sporting/B5.2.2"]) {
    await page.goto(path);
    await listening(page);
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    await expect(skip).toHaveCSS("clip-path", "none"); // in sight
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    expect(await page.evaluate(() => !!document.activeElement?.closest("main"))).toBe(true);
  }
});

test("a screen reader is told when the answer is there", async ({ page }) => {
  await page.goto("/");
  await ask(page);
  await expect(page.locator(".progress").getByRole("status")).toHaveText("Writing the answer");
  await expect(page.getByRole("status").filter({ hasText: /^Answer: .*articles are cited below it\.$/s })).toHaveCount(1);
});
