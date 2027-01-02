import { boxOf, expect, listening, test } from "./fixtures";

test("the log lists every issue, and says when the FIA's page was last looked at", async ({ page }) => {
  await page.goto("/regulations");
  await page.getByRole("link", { name: /how the rulebook got here/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "The rulebook log" })).toBeVisible();
  await expect(page.locator(".last-check time")).toHaveText("31 December 2026 at 17:58 UTC");
  const days = page.locator(".log-list ol > li");
  expect(await days.count()).toBeGreaterThanOrEqual(16);
  await expect(days.last()).toContainText("17 October 2024");
  await expect(days.last()).toContainText("The first issue");

  await days.filter({ hasText: "1 October 2026" }).getByRole("link", { name: "Sporting 2026, Issue 09" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("2026 Sporting Regulations Issue 09");
  await expect(page.locator(".change-list > header")).toContainText("50 reworded, 8 new, 2 only renumbered and 3 removed, compared with Issue 08");
  await expect(page.locator(".change ins").first()).toBeVisible();
  await page.getByRole("link", { name: "← Issue 08" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("2026 Sporting Regulations Issue 08");
});

test("the days can be gone through with the keyboard", async ({ page }) => {
  await page.goto("/regulations/log");
  await listening(page);
  const day = page.getByRole("slider", { name: "Day" });
  await expect(day).toHaveAttribute("aria-valuetext", /^\d+ \w+ 20\d\d: \d+ rules changed$/);
  await expect(day).toHaveValue((await day.getAttribute("max"))!); // the latest: no film for who doesn't want movement
  await day.focus();
  await page.keyboard.press("Home");
  await expect(day).toHaveAttribute("aria-valuetext", /^17 October 2024/);
  await expect(page.locator(".replay-now .on")).toContainText("The first issues");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(page.locator(".replay-now .on")).toContainText("26 February 2025");
  await page.locator(".replay-now .on").getByRole("link", { name: "Technical 2026, Issue 11" }).click();
  await expect(page).toHaveURL("/regulations/log/2026-technical-11");
});

test("a day can be picked where it stands, and a block says which rule it is", async ({ page }) => {
  await page.goto("/regulations/log");
  await listening(page);
  const days = page.locator(".replay-days li");
  await expect(days.nth(2)).toBeVisible(); // what is still hidden can't be scrolled to
  await page.locator(".replay").evaluate((el) => el.scrollIntoView());
  const third = await boxOf(days.nth(2));
  await page.mouse.click(third.x + third.width / 2, third.y + 40);
  await expect(page.locator(".replay-now .on")).toContainText("26 February 2025");
  await expect(days.nth(2)).toHaveClass("now");

  const blocks = await boxOf(page.locator(".replay canvas"));
  await page.mouse.move(blocks.x + 4, blocks.y + 4);
  const tip = page.locator(".replay .wall-tip");
  await expect(tip).toContainText("A1.1.1");
  await expect(tip).toContainText(/Changed on \d+ days?|Never changed/);
  await page.mouse.move(blocks.x + 4, blocks.y - 60);
  await expect(tip).toHaveCount(0);
});

test.describe("with movement", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });
  test("the picture plays from the first day to the last, and can be stopped", async ({ page }) => {
    test.slow(); // it takes its time
    await page.goto("/regulations/log");
    await page.locator(".replay canvas").scrollIntoViewIfNeeded();
    await page.getByRole("button", { name: "Pause" }).click();
    const day = page.getByRole("slider", { name: "Day" });
    const stopped = await day.inputValue();
    await page.waitForTimeout(1500);
    expect(await day.inputValue()).toBe(stopped);
    await page.getByRole("button", { name: "Replay" }).click();
    await expect(day).toHaveValue((await day.getAttribute("max"))!, { timeout: 25_000 });
    await expect(page.getByRole("button", { name: "Replay" })).toBeVisible();
  });
});

test("a rule's page tells in which issues it changed, and leads to what they did", async ({ page }) => {
  await page.goto("/regulations/sporting/B5.2.2@2027");
  const story = page.getByRole("region", { name: /changed this rule since 17 October 2024/ });
  const link = story.getByRole("link").first();
  const href = (await link.getAttribute("href"))!;
  expect(href).toMatch(/^\/regulations\/log\/20\d\d-sporting-\d\d#/);
  await link.click();
  await expect(page).toHaveURL(href);
  const change = page.locator(`[id="${href.split("#")[1]}"]`);
  await expect(change).toBeVisible();
  await expect(change).toBeInViewport();
});

test("a link opens the chapter it points into", async ({ page }) => {
  // so long that its chapters start closed
  await page.goto("/regulations/log/2026-technical-11");
  const chapter = page.locator("details.chapter").filter({ has: page.getByText("C3 Aerodynamic components", { exact: true }) });
  await expect(chapter).not.toHaveAttribute("open");
  const id = await chapter.locator(".change[id]").first().getAttribute("id");
  await page.goto("/"); // the same page with another # would not load again
  await page.goto(`/regulations/log/2026-technical-11#${id}`);
  await expect(chapter).toHaveAttribute("open");
  await expect(page.locator(`[id="${id}"]`)).toBeInViewport();
});

test("the log is there for feed readers, and an unknown issue isn't a page", async ({ page, request }) => {
  const feed = await request.get("/regulations/log/feed.xml");
  expect(feed.headers()["content-type"]).toContain("application/atom+xml");
  const text = await feed.text();
  expect(text.match(/<entry>/g)).toHaveLength(30);
  expect(text).toMatch(/<title>20\d\d \w+ Regulations[^<]*, Issue \d\d<\/title>/);
  await page.goto("/regulations/log/2026-sporting-99");
  await expect(page.locator('head meta[name="robots"]')).toHaveAttribute("content", /noindex/);
});
