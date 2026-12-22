import { expect, test } from "./fixtures";

const RACE_QUOTE = "For each Race, the Pit Lane exit will be opened forty (40) minutes";

test("an example question streams progress, then a cited answer", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Ask the rulebook/ })).toBeVisible();
  await page.getByRole("button", { name: "When is the pit lane exit opened before the race?" }).click();

  // the mock pauses on each stage, so the steps are visible while the answer is written
  const progress = page.getByRole("status").filter({ hasText: "Searching the regulations" });
  await expect(progress).toContainText("found Art. B5.2.2");
  await expect(progress.locator("li.active")).toHaveText("Writing the answer");

  const answer = page.locator(".message.assistant .answer");
  await expect(answer.locator(".answer-text")).toContainText("forty minutes");
  const cards = page.getByRole("list", { name: "Cited articles" }).locator(".citation");
  await expect(cards).toHaveCount(2);
  await expect(cards.first().locator(".quote")).toContainText(RACE_QUOTE);
  await expect(cards.nth(1).locator(".badge.future")).toBeVisible();
  await expect(answer.locator(".meta")).toContainText("1.2 s");

  // an inline reference jumps to its card
  await answer.locator(".ref", { hasText: "Art. B5.2.2, from 2027" }).click();
  await expect(cards.nth(1)).toBeFocused();
});

test("a citation opens its article with the quote highlighted", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "When is the pit lane exit opened before the race?" }).click();
  const card = page.locator(".citation").first();
  await card.getByRole("link", { name: "Read the full article" }).click();

  await expect(page).toHaveURL(/\/regulations\/sporting\/B5\.2\.2\?quote=/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Art. B5.2.2");
  const mark = page.locator("mark#quote");
  await expect(mark).toContainText(RACE_QUOTE);
  await expect(mark).toBeInViewport();
});

test("follow-ups are rewritten, and conversations survive a reload", async ({ page }) => {
  await page.goto("/");
  const box = page.getByLabel("Question");
  await box.fill("When is the pit lane exit opened before the race?");
  await box.press("Enter");
  await expect(page.locator(".answer-text")).toHaveCount(1);

  await expect(box).toHaveAttribute("placeholder", "Ask a follow-up…");
  await box.fill("And from 2027?");
  await box.press("Enter");
  await expect(page.getByRole("status")).toContainText("Reading your follow-up");
  const second = page.locator(".message.assistant").nth(1);
  await expect(second.locator(".interpreted")).toContainText(
    "Read as: When is the pit lane exit opened for reconnaissance laps from 2027?",
  );

  await page.reload();
  const saved = page.getByRole("complementary", { name: "Conversations" });
  await expect(saved.locator(".conversation")).toHaveText(["When is the pit lane exit opened before the race?"]);
  await saved.locator(".conversation").click();
  await expect(page.locator(".message.user")).toHaveCount(2);
  await expect(page.locator(".interpreted")).toHaveCount(1);

  await saved.getByRole("button", { name: /^Delete/ }).click();
  await expect(saved.locator(".conversation")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: /Ask the rulebook/ })).toBeVisible();
});

test("a question the rules don't cover is refused, without citations", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Who won the 2023 Monaco Grand Prix/ }).click();
  await expect(page.locator(".refusal-label")).toHaveText("The regulations found don't answer this");
  await expect(page.locator(".citation")).toHaveCount(0);
});

test("failures explain themselves and offer a retry; rate limits don't", async ({ page }) => {
  await page.goto("/");
  const box = page.getByLabel("Question");
  const alerts = page.locator(".thread").getByRole("alert");
  await box.fill("Make this fail please");
  await box.press("Enter");
  await expect(alerts).toHaveText(["Answer generation failedRetry"]);
  await alerts.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("status")).toContainText("Searching the regulations");
  await expect(alerts).toHaveCount(1); // the retry replaced the failed answer, then failed again

  await box.fill("Am I over the limit?");
  await box.press("Enter");
  await expect(alerts.nth(1)).toContainText("please wait a minute");
  await expect(alerts.nth(1).getByRole("button", { name: "Retry" })).toHaveCount(0);
});
