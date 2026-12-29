import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";

/** The drawing as it is now. */
async function drawn(page: Page): Promise<Buffer> {
  return page.locator(".scene canvas").screenshot();
}

test("picking a part shows its rules and a question to ask", async ({ page }) => {
  await page.goto("/");
  const parts = page.getByRole("list", { name: "Parts of the car" });
  await expect(parts.getByRole("button")).toHaveCount(14);
  const before = await drawn(page);

  const wing = parts.getByRole("button", { name: /Rear wing/ });
  await wing.click();
  await expect(wing).toHaveAttribute("aria-pressed", "true");
  const card = page.locator(".part-card");
  await expect(card).toContainText("Rear wing");
  await expect(card).toHaveCSS("opacity", "1");
  await expect(card.getByRole("link", { name: "Read these rules" })).toHaveAttribute(
    "href",
    /^\/regulations\/technical\/C3\.11\.1@2027$/,
  );
  expect((await drawn(page)).equals(before), "the camera turned to the part").toBe(false);

  await card.getByRole("button", { name: /rear wing flap/ }).click();
  await expect(page.locator(".message.user")).toHaveText("What positions can the rear wing flap have?");
  await expect(page.locator(".answer")).toBeVisible();
});

test("a part can be picked on the car itself", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".parts")).toBeVisible();
  // the middle of the car, whichever part is nearest
  await page.locator(".scene canvas").click({ position: { x: 900, y: 330 } });
  await expect(page.locator(".part-card")).toBeVisible();
  await expect(page.locator('.parts [aria-pressed="true"]')).toHaveCount(1);
});

test("without WebGL the page works and says something else", async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Ask the rulebook.");
  await expect(page.locator(".scene")).toHaveCount(0);
  await page.getByRole("button", { name: "How long is the race in 2027?" }).click();
  await expect(page.locator(".answer")).toBeVisible();
});

test.describe("with motion", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });

  test("the car introduces itself, and motion can be paused", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator(".part-card")).toContainText("Power unit", { timeout: 15_000 });
    await page.getByRole("button", { name: "Pause motion" }).click();
    await expect(page.locator(".part-card")).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole("button", { name: "Play motion" })).toBeVisible();
  });
});

for (const server of ["awake", "asleep"]) {
  test(`on a laptop nothing on the front page lies on something else, server ${server}`, async ({ page }) => {
    if (server === "asleep") await page.route("**/health", () => {}); // no reply
    await page.goto("/");
    await expect(page.getByRole("list", { name: "Parts of the car" })).toBeVisible();
    if (server === "asleep") await expect(page.getByText("Tyre warmers on.")).toBeVisible();
    const sizes = [[1920, 950], [1536, 864], [1440, 780], [1280, 720], [1366, 701], [1280, 700], [1366, 650], [1280, 661], [1280, 641], [1280, 600], [1100, 640], [1024, 768]];
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height });
      const edges = await page.evaluate(() => {
        const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect();
        const shown = [...document.querySelectorAll(".landing .column *")]
          .map((e) => e.getBoundingClientRect())
          .filter((r) => r.height > 0);
        return {
          header: box(".topbar").bottom,
          top: Math.min(...shown.map((r) => r.top)),
          end: Math.max(...shown.map((r) => r.bottom)),
          parts: box(".parts").top,
        };
      });
      expect(edges.top, `top at ${width}x${height}`).toBeGreaterThanOrEqual(edges.header);
      expect(edges.end, `end at ${width}x${height}`).toBeLessThanOrEqual(edges.parts);
    }
  });
}
