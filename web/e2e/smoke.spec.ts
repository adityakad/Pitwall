// Run against a deployed site: E2E_BASE_URL=https://… npx playwright test
// Uses the real API, so it makes one real Gemini call (inside the free quota). The first
// request may wake the API host, which can take a minute: the timeouts allow for that.
import { ask, expect, listening, test } from "./fixtures";

test("the live site answers a question with a verified citation, and shares it", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await ask(page, "How long can the wheelbase of the car be?"); // not a suggested one: those are prepared
  const cards = page.getByRole("list", { name: "Cited articles" }).locator(".citation");
  await expect(cards.first()).toBeVisible();
  await expect(page.locator(".refusal-label")).toHaveCount(0);
  await expect(cards.locator(".article-id")).toContainText(["Art. C2.3.3"]);
  await expect(page.locator(".answer-text")).toContainText(/3[,. ]?400\s?mm|3\.4\s?m/);

  // No button here means the API has no SHARE_SECRET.
  await page.getByRole("button", { name: "Share answer" }).click();
  await expect(page.getByRole("button", { name: "Link copied" })).toBeVisible();
  await page.goto(await page.evaluate(() => navigator.clipboard.readText()));
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "How long can the wheelbase of the car be?",
  );
  await expect(cards.locator(".article-id")).toContainText(["Art. C2.3.3"]);
});

test("the live site answers a suggested question at once", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("button", { name: "What is the maximum wheelbase of the car?" }).click();
  await expect(page.locator(".answer-text")).toContainText("3400mm", { timeout: 1000 });
  await page.goto("/answer/halo");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What tests must the secondary roll structure pass?");
});

test("the live site lists what changes, word by word", async ({ page }) => {
  await page.goto("/regulations/changes");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What changes next");
  await expect(page.locator(".change").first().locator("ins").first()).toBeVisible();
});

test("the live regulations browser serves an article", async ({ page }) => {
  await page.goto("/regulations/sporting/B5.2.2");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Art. B5.2.2");
  await expect(page.locator(".entry-text")).toContainText("reconnaissance");
});

test("the live evals page shows its score, and links have a preview image", async ({ page, request }) => {
  await page.goto("/evals");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Right \d+ times out of \d+/);
  for (const path of ["/", "/evals", "/answer/halo"]) {
    await page.goto(path);
    // absolute, and on this site: a chat app fetches it from outside
    const url = (await page.locator('meta[property="og:image"]').getAttribute("content"))!;
    expect(url).toMatch(/^https:\/\//);
    const image = await request.get(url);
    expect([image.status(), image.headers()["content-type"]], url).toEqual([200, "image/png"]);
  }
});
