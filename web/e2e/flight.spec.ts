import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";

const nav = (page: Page, name: string) => page.getByRole("navigation", { name: "Main" }).getByRole("link", { name });
const flight = (page: Page) => page.locator("canvas.flight");

/** Until the lines can fly: that part loads when the page has nothing better to do. */
async function ready(page: Page) {
  await expect(flight(page)).toHaveAttribute("data-ready", "yes");
}

test.describe("with motion", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });
  test.setTimeout(60_000); // every frame is drawn in software here

  test("the car becomes the wall, the wall the grid, and the grid goes into the wordmark", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator(".parts")).toBeVisible();
    await ready(page);

    await nav(page, "Regulations").click();
    await expect(flight(page)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("The whole rulebook");
    await expect(page.locator(".wall")).toHaveAttribute("data-landing", "yes");
    await expect(flight(page)).toBeHidden({ timeout: 30_000 });
    await expect(page.locator(".wall")).not.toHaveAttribute("data-landing");
    await expect(page.locator(".cells").first()).toHaveCSS("opacity", "1");

    await nav(page, "Race start").click();
    await expect(flight(page)).toBeVisible();
    await expect(flight(page)).toBeHidden({ timeout: 30_000 });
    await expect(page.locator(".start-canvas")).toHaveCSS("opacity", "1");

    await nav(page, "Evals").click();
    await expect(flight(page)).toHaveAttribute("data-over", "true"); // to the bar at the top, in front of it
    await expect(flight(page)).toBeHidden({ timeout: 30_000 });
    await expect(page.locator("html")).not.toHaveAttribute("data-flight");
  });

  test("a change of mind on the way ends on the right page, with its picture", async ({ page }) => {
    await page.goto("/regulations");
    await ready(page);
    await nav(page, "Car").click();
    await expect(page).toHaveURL(/\/car/);
    await expect(flight(page)).toBeVisible();
    await nav(page, "Daily").click();
    await expect(page).toHaveURL(/\/daily$/);
    await page.goBack();
    await expect(page).toHaveURL(/\/car/);
    await expect(flight(page)).toBeHidden({ timeout: 30_000 });
    await expect(page.locator(".car-picture canvas")).toHaveCSS("opacity", "1");
    await expect(page.locator(".car-labels")).toContainText("Length", { timeout: 20_000 });
  });

  test("without WebGL pages simply change", async ({ page }) => {
    await page.addInitScript(() => {
      HTMLCanvasElement.prototype.getContext = () => null;
    });
    await page.goto("/evals");
    await nav(page, "Regulations").click();
    await expect(page.locator(".cells").first()).toHaveCSS("opacity", "1");
    await expect(flight(page)).toBeHidden();
  });
});

test("whoever wants no motion gets none", async ({ page }) => {
  await page.goto("/regulations");
  await nav(page, "Ask").click();
  await expect(page.locator(".parts")).toBeVisible();
  await expect(page.locator(".scene canvas")).toHaveCSS("opacity", "1");
  await expect(flight(page)).toBeHidden();
  await expect(flight(page)).not.toHaveAttribute("data-ready");
});
