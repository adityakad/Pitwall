import { LIVE_QUESTION, ask, expect, test } from "./fixtures";

const RACE_QUOTE = "For each Race, the Pit Lane exit will be opened forty (40) minutes";

test("a question streams progress, then a cited answer", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /This car is made of rules/ })).toBeVisible();
  await ask(page);

  // the mock pauses on each stage, so the steps are visible while the answer is written
  await expect(page.locator(".progress").getByRole("status")).toHaveText("Writing the answer");
  await expect(page.locator(".progress")).toContainText("Found Art. B5.2.2");
  await expect(page.locator(".lights .on")).toHaveCount(4);

  const answer = page.locator(".message.assistant .answer");
  const map = page.getByRole("list", { name: "Articles on the map" });
  await expect(answer.locator(".answer-text")).toContainText("at least one reconnaissance lap");
  const cards = page.getByRole("list", { name: "Cited articles" }).locator(".citation");
  await expect(cards).toHaveCount(2);
  await expect(cards.nth(1).locator(".quote")).toContainText(RACE_QUOTE);
  await expect(cards.nth(1).locator(".badge.gone")).toHaveText("2026 only");
  await expect(cards.first().locator(".badge")).toHaveCount(0);
  await expect(answer.locator(".meta")).toContainText("1.2 s");

  // an inline reference jumps to its card
  await answer.locator(".ref", { hasText: "Art. B5.2.2, 2026 version" }).click();
  await expect(cards.nth(1)).toBeFocused();

  // the map names what was read, and pointing at a card lights it up there
  await expect(map.locator("li.cited")).toHaveCount(2);
  await expect(map.locator("li.cited").first()).toHaveCSS("opacity", "1"); // shown once the map has formed
  await cards.first().hover();
  await expect(map.locator("li.hovered")).toHaveText(/B5\.2\.2.*Reconnaissance/);
});

test("opening any page wakes the API, and asks it once", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => void (r.url().endsWith(":8787/health") && asked.push(page.url())));
  await page.goto("/evals");
  await expect.poll(() => asked.length).toBe(1);
  await page.goto("/");
  await expect(page.getByPlaceholder("Ask about the rules")).toBeVisible();
  await expect.poll(() => asked.length).toBe(2);
});

test("a suggested question is answered at once, with the API asleep", async ({ page }) => {
  await page.route(/:8787\/(health|ask)/, () => {}); // no reply, like a host that is waking up
  await page.goto("/");
  await expect(page.getByText("Suggested questions answer at once")).toBeVisible();
  const start = Date.now();
  await page.getByRole("button", { name: "When is the pit lane exit opened before the race?" }).click();
  await expect(page.locator(".answer-text")).toContainText("(Art. B5.2.2)");
  expect(Date.now() - start).toBeLessThan(1000);
  await expect(page.locator(".citation .verified").first()).toHaveText("Checked word for word");
  await expect(page.locator(".meta")).toContainText(/prepared on \d+ \w+ 20\d\d/);

  await page.goto("/answer/pit-exit-before-race"); // its link
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("When is the pit lane exit opened before the race?");
  await expect(page.locator(".citation")).not.toHaveCount(0);
});

test("a citation opens its article with the quote highlighted", async ({ page }) => {
  await page.goto("/");
  await ask(page);
  const card = page.locator(".citation", { hasText: RACE_QUOTE });
  await card.getByRole("link", { name: "Read the full article" }).click();

  await expect(page).toHaveURL(/\/regulations\/sporting\/B5\.2\.2\?quote=/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Art. B5.2.2");
  const mark = page.locator("mark#quote");
  await expect(mark).toContainText(RACE_QUOTE);
  await expect(mark).toBeInViewport();

  await page.goBack(); // to the same conversation, not to an empty page
  await expect(page.locator(".message.user")).toHaveCount(1);
  await expect(page.locator(".citation")).toHaveCount(2);
});

test("follow-ups are rewritten, and conversations survive a reload", async ({ page }) => {
  await page.goto("/");
  const box = page.getByLabel("Question");
  await ask(page);
  await expect(page.locator(".answer-text")).toHaveCount(1);

  await expect(box).toHaveAttribute("placeholder", "Ask a follow-up…");
  await box.fill("And in 2026?");
  await box.press("Enter");
  await expect(page.locator(".progress")).toContainText("Read as: When was the pit lane exit opened");
  const second = page.locator(".message.assistant").nth(1);
  await expect(second.locator(".interpreted")).toContainText(
    "Read as: When was the pit lane exit opened for reconnaissance laps in 2026?",
  );

  await page.reload();
  await expect(page.locator(".message.user")).toHaveCount(2); // the URL holds the conversation
  await page.getByRole("button", { name: "New question" }).click();
  await expect(page.getByRole("heading", { name: /This car is made of rules/ })).toBeVisible();

  await page.getByRole("button", { name: "History" }).click();
  const saved = page.getByRole("complementary", { name: "Conversations" });
  await expect(saved.getByRole("button", { name: "Close" })).toBeFocused();
  await expect(saved.locator(".conversation")).toHaveText([LIVE_QUESTION]);
  await saved.locator(".conversation").click();
  await expect(page.locator(".message.user")).toHaveCount(2);
  await expect(page.locator(".interpreted")).toHaveCount(1);

  await page.getByRole("button", { name: "History" }).click();
  await page.keyboard.press("Escape");
  await expect(saved).toHaveCount(0);
  await page.getByRole("button", { name: "History" }).click();
  await saved.getByRole("button", { name: /^Delete/ }).click();
  await expect(saved.locator(".conversation")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: /This car is made of rules/ })).toBeVisible();
});

test("a question the rules don't cover is refused, without citations", async ({ page }) => {
  await page.goto("/");
  await ask(page, "Who won in Monaco in 2022?");
  await expect(page.getByText("Searching again in the rulebook's words")).toBeVisible();
  await expect(page.locator(".refusal-label")).toHaveText("The regulations found don't answer this");
  await expect(page.locator(".citation")).toHaveCount(0);
  await page.getByText("How this was answered").click();
  await expect(page.getByText("PitWall searched for “final classification of a race”")).toBeVisible();
});

test("a rule the FIA has deleted is named, and shown crossed out", async ({ page }) => {
  await page.goto("/");
  await ask(page, "What is a Rain Hazard?");
  await expect(page.locator(".refusal-label")).toHaveText("No longer a rule");
  const card = page.getByRole("region", { name: "Deleted rule: Rain Hazard" });
  await expect(card.locator("del")).toHaveCount(3);
  await expect(card.getByRole("link", { name: /See it crossed out/ })).toHaveAttribute("href", /iss_09.*\.pdf#page=8$/);
  await page.getByText("How this was answered").click();
  await expect(page.locator(".how-steps")).toContainText("a rule the FIA has crossed out");
});

test("failures explain themselves and offer a retry; rate limits don't", async ({ page }) => {
  await page.goto("/");
  const box = page.getByLabel("Question");
  const alerts = page.locator(".thread").getByRole("alert");
  await box.fill("Make this fail please");
  await box.press("Enter");
  await expect(alerts).toHaveText(["Answer generation failedRetry"]);
  await alerts.getByRole("button", { name: "Retry" }).click();
  await expect(page.locator(".progress")).toBeVisible();
  await expect(alerts).toHaveCount(1); // the retry replaced the failed answer, then failed again

  await box.fill("Am I over the limit?");
  await box.press("Enter");
  await expect(alerts.nth(1)).toContainText("please wait a minute");
  await expect(alerts.nth(1).getByRole("button", { name: "Retry" })).toHaveCount(0);
});
