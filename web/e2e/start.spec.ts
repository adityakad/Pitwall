import type { Page } from "@playwright/test";
import { expect, listening, test } from "./fixtures";

const clock = (page: Page) => page.locator(".start-clock span");
const lights = (page: Page, lit: string) => expect(page.locator(".start-lamps")).toHaveAttribute("data-lit", lit, { timeout: 12_000 });

test("scrolling runs the clock, and every step leads to its rule", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("link", { name: "Take the start yourself" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Forty minutes to lights out");
  const canvas = page.locator(".start-canvas");
  const empty = await canvas.screenshot();

  const step = page.getByRole("listitem").filter({ hasText: "Wheels on, blankets off the power" });
  await step.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "instant" }));
  await expect(clock(page)).toHaveText("5:00");
  expect((await canvas.screenshot()).equals(empty), "the grid has filled up").toBe(false);

  await expect(step.getByRole("link")).toHaveAttribute("href", /^\/regulations\/sporting\/B5\.5\.3\?/);

  await page.getByRole("link", { name: "Art. B5.2.2" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Art. B5.2.2");
});

test("the start is yours: too early is a false start, on time gets a time", async ({ page }) => {
  await page.addInitScript(() => {
    Math.random = () => 0.8; // a wait long enough to see the fifth light
  });
  await page.goto("/start#lights");
  const game = page.locator(".start-game");
  await expect(clock(page)).toHaveText("Lights");
  await game.getByRole("button", { name: "Take the start" }).click();
  await lights(page, "1");
  await page.keyboard.press("Space");
  await expect(game).toContainText("Until the third red light");
  await lights(page, "3");
  await page.mouse.click(700, 300); // anywhere
  await expect(game).toContainText("False start");
  await expect(game.getByRole("link", { name: "Art. B5.11.1" })).toBeVisible();

  await expect(game.getByRole("button", { name: "Again" })).toBeFocused(); // the keyboard isn't lost
  await page.keyboard.press("Enter");
  await expect(game).toContainText("Go when the lights go out");
  await lights(page, "5");
  await lights(page, "out");
  await page.keyboard.press("Space");
  await expect(game.locator(".start-time")).toHaveText(/^\d\.\d{3} s$/);
  await expect(game).toContainText("Your best so far.");
  await page.reload();
  expect(await page.evaluate(() => Number(localStorage.getItem("pitwall:best-start")))).toBeGreaterThan(0);
});

test("scrolling away leaves the grid", async ({ page }) => {
  await page.goto("/start#lights");
  await expect(clock(page)).toHaveText("Lights");
  await page.getByRole("button", { name: "Take the start" }).click();
  await lights(page, "pre");
  await page.evaluate(() => scrollTo({ top: 0, behavior: "instant" }));
  await expect(page.getByRole("button", { name: "Take the start" })).toBeAttached();
});

test("without WebGL there are the steps, and lights to react to", async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  await page.goto("/start");
  await expect(page.getByText("Guests, please leave")).toBeVisible();
  await page.getByRole("button", { name: "Take the start" }).click();
  await lights(page, "1");
  const lamps = page.locator(".start-lamps span");
  await expect(lamps.first()).toBeVisible();
  const color = (n: number) => lamps.nth(n).evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(await color(0)).not.toBe(await color(4));
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the start fits, and each card is whole when its time comes", async ({ page }) => {
    await page.goto("/start");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    for (const li of await page.locator(".start-steps li").all()) {
      await li.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "instant" }));
      const card = (await li.locator(".start-card").boundingBox())!;
      expect(card.y).toBeGreaterThan(200); // below the clock
      expect(card.y + card.height).toBeLessThanOrEqual(844);
    }
  });
});
