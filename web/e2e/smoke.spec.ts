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
  // One that no stored answer fits, in any wording: only then the model answers. The article
  // is the one of the season in force: this rule was C5.17.6 in 2026.
  await ask(page, "What voltage may the car's electrics never exceed?");
  const cards = page.getByRole("list", { name: "Cited articles" }).locator(".citation");
  await expect(cards.first()).toBeVisible();
  await expect(page.locator(".refusal-label")).toHaveCount(0);
  await expect(cards.locator(".article-id")).toContainText(["Art. C5.17.5"]);
  await expect(page.locator(".answer-body")).toContainText(/1[,. ]?000\s?V|1\s?kV/);
  await expect(page.getByText("Already answered as")).toHaveCount(0);

  // No button here means the API has no SHARE_SECRET.
  await page.getByRole("button", { name: "Share answer" }).click();
  await expect(page.getByRole("button", { name: "Link copied" })).toBeVisible();
  await page.goto(await page.evaluate(() => navigator.clipboard.readText()));
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "What voltage may the car's electrics never exceed?",
  );
  await expect(cards.locator(".article-id")).toContainText(["Art. C5.17.5"]);
});

test("the live site answers a suggested question at once", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("button", { name: "How long is the race in 2027?" }).click();
  await expect(page.locator(".answer-body")).toContainText("290", { timeout: 1000 });
  await page.goto("/answer/halo");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What tests must the secondary roll structure pass?");
});

test("the live site knows a checked question in other words", async ({ page }) => {
  await page.goto("/");
  await ask(page, "How long can the wheelbase of the car be?");
  await expect(page.locator(".answer-body")).toContainText("3400mm");
  await expect(page.getByText("Already answered as")).toContainText("What is the maximum wheelbase of the car?");
});

test("an assistant can read a rule from the live API", async ({ page }) => {
  await page.goto("/connect");
  await listening(page);
  await page.getByRole("button", { name: "Read a rule" }).click();
  await page.getByRole("textbox", { name: "Article number" }).fill("C2.3.3");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".radio-reply")).toContainText("Live, in");
  await expect(page.getByRole("region", { name: "What the assistant gets" })).toContainText("3400mm");
});

test("the live site lists what changes, word by word", async ({ page }) => {
  await page.goto("/regulations/changes");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What changed in 2027");
  const chapter = page.locator("details", { has: page.locator(".change ins") }).first();
  await chapter.locator("summary").click();
  await expect(chapter.locator(".change ins").first()).toBeVisible();
});

test("the live log shows every issue, and what one changed", async ({ page }) => {
  await page.goto("/regulations/log");
  await expect(page.locator(".last-check")).toContainText("the FIA's page");
  await page.locator(".log-list").getByRole("link", { name: "Sporting 2026, Issue 09" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("2026 Sporting Regulations Issue 09");
  await expect(page.locator(".change ins").first()).toBeVisible();
});

test("the live regulations browser serves an article", async ({ page }) => {
  await page.goto("/regulations/sporting/B5.2.2");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Art. B5.2.2");
  await expect(page.locator(".entry-text")).toContainText("reconnaissance");
});

test("the live evals page shows its score, and links have a preview image", async ({ page, request }) => {
  await page.goto("/evals");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Right \d+ times out of \d+/);
  for (const path of ["/", "/evals", "/start", "/car", "/daily", "/daily/2026-12-20", "/connect", "/answer/halo"]) {
    await page.goto(path);
    // absolute, and on this site: a chat app fetches it from outside
    const url = (await page.locator('meta[property="og:image"]').getAttribute("content"))!;
    expect(url).toMatch(/^https:\/\//);
    const image = await request.get(url);
    expect([image.status(), image.headers()["content-type"]], url).toEqual([200, "image/png"]);
  }
});
