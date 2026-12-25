import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { expect, listening, test } from "./fixtures";

interface Question {
  question: string;
  choices: string[];
  right: number;
}
const { since, questions } = JSON.parse(readFileSync("data/daily.json", "utf8")) as { since: string; questions: Question[] };
const day = (n: number) => new Date(Date.parse(since) + n * 86_400_000).toISOString().slice(0, 10);

const picture = (page: Page) => page.locator(".daily-picture canvas");
const choice = (page: Page, name: string) => page.getByRole("list", { name: "Choices" }).getByRole("button", { name });
const result = (page: Page) => page.locator(".daily-result");
const week = (page: Page) => page.getByRole("navigation", { name: "The last days" });

/** The picture, once the question mark stands. */
async function drawn(page: Page) {
  await expect(picture(page)).toHaveAttribute("data-drawn", "yes");
  return picture(page).screenshot();
}

test("today's question: a choice, then the article that settles it", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("link", { name: /Today's question/ }).click();
  await expect(page).toHaveURL("/daily");
  const today = Math.round((Date.parse(new Date().toISOString().slice(0, 10)) - Date.parse(since)) / 86_400_000);
  const asked = questions[today % questions.length];
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(asked.question);
  await expect(result(page)).toBeEmpty(); // nothing is given away

  const before = await drawn(page);
  const wrong = asked.choices[(asked.right + 1) % 3];
  await choice(page, wrong).click();
  await expect(result(page)).toContainText("Not this time.");
  await expect(choice(page, asked.choices[asked.right])).toContainText("This is right");
  await expect(choice(page, wrong)).toContainText("Your answer");
  await expect(choice(page, wrong)).toBeDisabled();
  await expect(result(page).getByRole("link", { name: /^(Art\.|Appendix)/ })).toHaveAttribute("href", /^\/regulations\/[a-z-]+\/.+\?/);
  expect((await picture(page).screenshot()).equals(before), "the points spell the answer").toBe(false);

  await page.reload();
  await expect(result(page)).toContainText("Not this time."); // a day is played once
});

test("the week keeps the score, and leads to the days before", async ({ page }) => {
  await page.goto(`/daily/${day(2)}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("How far must a race go in 2027, at least, anywhere but in Monaco?");
  await choice(page, "More than 290 km").click();
  await expect(result(page)).toContainText("Right.");
  await expect(result(page)).toContainText("Art. B2.5.2, Race Session Distance, from 2027 on.");
  await expect(result(page).getByRole("link", { name: "Art. B2.5.2" })).toHaveAttribute("href", /^\/regulations\/sporting\/B2\.5\.2@2027\?/);
  await expect(week(page)).toContainText("1 of 1 right");
  await expect(week(page)).toContainText(/The next question comes in (\d+ h )?\d+ min\./);

  await week(page).getByRole("link", { name: /^(The day after|Today's question)$/ }).click();
  await expect(page).toHaveURL(`/daily/${day(3)}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(questions[3].question);
  await expect(result(page)).toBeEmpty();
  await choice(page, questions[3].choices[(questions[3].right + 1) % 3]).click();
  await expect(week(page)).toContainText("1 of 2 right");
});

test("a link sent to a friend asks, and gives nothing away", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(`/daily/${day(0)}`);
  const { question, choices, right } = questions[0];
  await choice(page, choices[right]).click();
  await page.getByRole("button", { name: "Ask a friend" }).click();
  await expect(page.getByRole("button", { name: "Link copied" })).toBeVisible();
  const [text, link] = (await page.evaluate(() => navigator.clipboard.readText())).split("\n");
  expect(text).toBe(`${question} I knew it. Do you?`);
  expect(new URL(link).pathname).toBe(`/daily/${day(0)}`);
  await expect(page.getByRole("link", { name: "Ask PitWall about it" })).toHaveAttribute("href", `/?ask=${encodeURIComponent(question)}`);
  await expect(page).toHaveTitle(/^The question of Friday 18 December/);
});

test("tomorrow stays closed", async ({ page }) => {
  const tomorrow = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);
  for (const closed of [tomorrow, day(-1), "2027-02-30", "soon"]) {
    expect((await page.goto(`/daily/${closed}`))!.status(), closed).toBe(404);
  }
});

test("without 3D, the letters are text", async ({ page }) => {
  await page.addInitScript(() => {
    const real = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return kind === "webgl2" ? null : (real as (...args: unknown[]) => unknown).call(this, kind, ...rest);
    } as typeof real;
  });
  await page.goto(`/daily/${day(2)}`);
  await expect(page.locator(".daily-stage")).toHaveText("?");
  await expect(picture(page)).toHaveCount(0);
  await choice(page, "More than 290 km").click();
  await expect(page.locator(".daily-stage")).toHaveText("290 KM");
  await expect(result(page)).toContainText("Right.");
});

test.describe("with motion", () => {
  test.use({ contextOptions: { reducedMotion: "no-preference" } });

  test("the points pass the map, where the article gets its name, before the answer is told", async ({ page }) => {
    await page.goto(`/daily/${day(2)}`);
    await drawn(page);
    await choice(page, "More than 305 km").click();
    await expect(result(page)).toBeEmpty();
    const tag = page.locator(".daily-picture span");
    await expect(tag).toHaveText("Art. B2.5.2");
    await expect.poll(() => tag.evaluate((el) => Number(getComputedStyle(el).opacity)), { intervals: [50], timeout: 20_000 }).toBeGreaterThan(0.3);
    await expect(result(page)).toContainText("Not this time.", { timeout: 20_000 });
  });
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the question and its choices fit on the screen", async ({ page }) => {
    await page.goto(`/daily/${day(0)}`);
    await expect(choice(page, questions[0].choices[2])).toBeInViewport({ ratio: 1 });
    await choice(page, questions[0].choices[2]).click();
    await expect(result(page)).toContainText("Right.");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
});
