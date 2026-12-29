import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { expect, listening, test } from "./fixtures";

const EXAMPLES = JSON.parse(readFileSync("data/incidents.json", "utf8")) as { slug: string; label: string; incident: string }[];
const panel = (page: Page) => page.locator(".panel canvas");
const verdict = (page: Page) => page.locator(".verdict");

async function judge(page: Page, incident: string) {
  await page.getByLabel("What happened?").fill(incident);
  await page.getByRole("button", { name: "Judge it" }).click();
}

test("what happened, the verdict on the panel, the rule and the penalty", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("main").getByRole("link", { name: "Was that legal?" }).click();
  await expect(page).toHaveURL("/was-that-legal");
  await expect(panel(page)).toHaveAttribute("data-drawn", "yes");
  const idle = await panel(page).screenshot();
  await page.getByLabel("What happened?").fill("A car leaves its pit box and nearly hits another one");
  const typed = await panel(page).screenshot();
  expect(typed.equals(idle), "the panel writes along").toBe(false);

  await page.getByRole("button", { name: "Judge it" }).click();
  await expect(page.locator(".read-list")).toContainText("B1.6.3 Pit Lane Driving");
  await expect(verdict(page)).toHaveText("Not legal");
  expect((await panel(page).screenshot()).equals(typed)).toBe(false);
  await expect(page.locator(".boards")).toContainText("Drive-through");
  await page.getByText("How this was judged").click();
  await expect(page.locator(".how")).toContainText("Verdict written");
  await expect(page.locator(".how")).toContainText("“release of cars from a pit stop position” and “safety in the pit lane”");

  // the session wasn't said: with it, the penalty is another one
  await page.getByRole("button", { name: "It was in qualifying." }).click();
  await expect(page.locator(".incident")).toHaveText("A car leaves its pit box and nearly hits another one. It was in qualifying.");
  await expect(page.locator(".boards")).toHaveText(/Lap time deleted\s*Grid drop/);
});

test("back from the article, the verdict is still there", async ({ page }) => {
  await page.goto("/was-that-legal");
  await listening(page);
  await judge(page, "In the race a car leaves its pit box and nearly hits another one.");
  await page.getByRole("list", { name: "Rules that decide it" }).getByRole("link", { name: "Read the full article" }).click();
  await expect(page).toHaveURL(/\/regulations\/sporting\/B1\.6\.3/);
  await page.goBack();
  await expect(verdict(page)).toHaveText("Not legal");
  await page.reload();
  await expect(verdict(page)).toHaveText("Not legal");
  await page.getByRole("button", { name: "Judge something else" }).click();
  await expect(page.getByLabel("What happened?")).toBeFocused();
  await expect(page).toHaveURL("/was-that-legal");
});

test("a verdict can be sent to somebody, and rated", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/was-that-legal");
  await listening(page);
  await judge(page, "In the race a car leaves its pit box and nearly hits another one.");
  await page.getByRole("button", { name: "Yes" }).click();
  await expect(page.locator(".rating")).toContainText("Thanks.");
  await page.getByRole("button", { name: "Share verdict" }).click();
  await expect(page.getByRole("button", { name: "Link copied" })).toBeVisible();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  const response = await page.goto(link);
  expect(response!.headers()["x-robots-tag"]).toBe("noindex");
  await expect(page.locator(".case")).toContainText("Judged by PitWall on 29 December 2026, by the rules of 2026.");
  await expect(verdict(page)).toHaveText("Not legal");
});

test("the examples open at once, also the same one twice", async ({ page }) => {
  await page.goto("/was-that-legal");
  await listening(page);
  const cases = page.getByRole("navigation", { name: /judged|Other/ });
  await cases.getByRole("link", { name: EXAMPLES[1].label }).click();
  await expect(page).toHaveURL(`/was-that-legal/${EXAMPLES[1].slug}`);
  await expect(page.locator(".incident")).toHaveText(EXAMPLES[1].incident);
  await expect(verdict(page)).toHaveText("Legal");
  await expect(cases.getByRole("link")).toHaveCount(EXAMPLES.length - 1);
  await page.getByRole("button", { name: "Judge something else" }).click();
  await cases.getByRole("link", { name: EXAMPLES[1].label }).click();
  await expect(verdict(page)).toHaveText("Legal");
  await expect(page).toHaveURL(`/was-that-legal/${EXAMPLES[1].slug}`);
});

test("a mistake keeps the text, and a broken link says so", async ({ page }) => {
  await page.goto("/was-that-legal");
  await listening(page);
  await judge(page, "A car goes over the limit in the pit lane");
  await expect(page.locator(".legal-form .error")).toContainText("Try again in 60 seconds");
  await expect(page.getByLabel("What happened?")).toHaveValue("A car goes over the limit in the pit lane");
  for (const token of ["nobody-made-this", "no.verdict"]) {
    await page.goto(`/was-that-legal/${token}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Not a PitWall verdict");
  }
});

test.describe("with movement", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });

  test("the flag waves, then hangs still", async ({ page }) => {
    await page.goto(`/was-that-legal/${EXAMPLES[0].slug}`);
    await expect(panel(page)).toHaveAttribute("data-drawn", "yes");
    await page.waitForTimeout(1200);
    const [one, two] = [await panel(page).screenshot(), (await page.waitForTimeout(400), await panel(page).screenshot())];
    expect(one.equals(two), "waves").toBe(false);
    await page.waitForTimeout(4500);
    const [three, four] = [await panel(page).screenshot(), (await page.waitForTimeout(400), await panel(page).screenshot())];
    expect(three.equals(four), "hangs still").toBe(true);
  });
});
