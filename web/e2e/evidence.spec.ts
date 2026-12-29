import { readFileSync } from "node:fs";
import { type APIRequestContext, type Page } from "@playwright/test";
import type { EvalQuestion } from "../lib/evals";
import { ask, expect, listening, test } from "./fixtures";

test("an answer shows how it was found, written and checked", async ({ page }) => {
  await page.goto("/");
  await ask(page);
  const how = page.locator("details.how");
  await expect(how.getByRole("table")).toBeHidden(); // for those who want to know
  await how.getByText("How this was answered").click();
  await expect(how.getByRole("table")).toBeVisible();
  const cited = how.getByRole("row", { name: /B5\.2\.2.*cited/ }).first();
  await expect(cited).toContainText("1st");
  await expect(how).toContainText(/tokens in and [\d,]+ out/);
  await expect(how).toContainText("word for word");
  await how.getByRole("link", { name: "See how often answers are right" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Right \d+ times out of \d+/);
});

test("an answer can be called wrong, with a reason, and it stays marked", async ({ page }) => {
  await page.goto("/");
  await ask(page);
  const rating = page.getByRole("group", { name: "Was this right?" });
  const sent = () => page.waitForRequest((r) => r.url().endsWith("/feedback") && r.method() === "POST");
  const [no] = await Promise.all([sent(), rating.getByRole("button", { name: "No" }).click()]);
  expect(no.postDataJSON()).toMatchObject({ right: false, reason: null });
  await page.getByRole("radio", { name: "It leaves something out" }).check();
  await page.getByLabel("What should it say?").fill("The formation lap");
  const [why] = await Promise.all([sent(), page.locator(".rating").getByRole("button", { name: "Send" }).click()]);
  expect(why.postDataJSON()).toMatchObject({ right: false, reason: "incomplete", note: "The formation lap" });
  await expect(page.locator(".rating")).toContainText("Thanks. Once checked, this becomes a test question.");

  await page.reload();
  await expect(rating.getByRole("button", { name: "No" })).toHaveAttribute("aria-pressed", "true");
});

test("a suggested question's answer can be rated too", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("button", { name: "How long is the race in 2027?" }).click();
  const rating = page.getByRole("group", { name: "Was this right?" });
  await rating.getByRole("button", { name: "Yes" }).click();
  await expect(rating).toContainText("Thanks.");
});

test("another wording gets the answer that is there, or its own if asked for", async ({ page }) => {
  await page.goto("/");
  await ask(page, "When does the pit exit open before the Grand Prix?");
  const note = page.getByText("Already answered as: When does the pit lane exit open for the race?");
  await expect(note).toBeVisible();
  const again = page.waitForRequest((r) => r.url().endsWith("/ask/stream"));
  await page.getByRole("button", { name: "Answer mine instead" }).click();
  expect((await again).postDataJSON()).toMatchObject({ fresh: true, history: [] });
  await expect(page.getByRole("list", { name: "Cited articles" })).toBeVisible();
  await expect(note).toBeHidden();
  await expect(page.locator(".message.user")).toHaveCount(1); // asked again, not a second time
});

test("a prepared answer opened from its link shows the same", async ({ page }) => {
  await page.goto("/answer/halo");
  await page.getByText("How this was answered").click();
  await expect(page.locator("details.how").getByRole("row").nth(1)).toContainText(/\d(st|nd|rd|th)/);
});

test("the evals page starts with what went wrong, and opens any question", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("link", { name: "Evals" }).click();
  const asked = page.getByRole("list", { name: "Questions" }).getByRole("listitem");
  await expect(asked.first()).toBeVisible();
  const { questions } = JSON.parse(readFileSync("data/evals.json", "utf8")) as { questions: EvalQuestion[] };
  const wrong = questions.filter((q) => !["right", "refused"].includes(q.outcome)).length;
  await expect(asked).toHaveCount(wrong);

  await asked.first().locator("summary").click();
  await expect(asked.first()).toContainText("The rule is in");
  await expect(asked.first().getByRole("link", { name: "Ask PitWall this" })).toHaveAttribute("href", /^\/\?ask=/);

  const incomplete = asked.filter({ hasText: "Left something out" }).first();
  await incomplete.locator("summary").click();
  await expect(incomplete).toContainText("It didn't say");

  await page.getByRole("button", { name: /^All/ }).click();
  await expect(asked).toHaveCount(await page.locator(".bars i").count());

  await page.locator(".bars .bad").first().click();
  await expect(asked).toHaveCount(1);
  await expect(asked.first()).toContainText("PitWall said");
  await page.getByRole("button", { name: /^What went wrong/ }).click();
  await expect(asked).toHaveCount(wrong);
});

async function preview(page: Page, request: APIRequestContext, path: string) {
  await page.goto(path);
  const url = (await page.locator('meta[property="og:image"]').getAttribute("content"))!;
  await expect(page.locator('meta[name="twitter:card"]')).toHaveAttribute("content", "summary_large_image");
  const image = await request.get(new URL(url).pathname + new URL(url).search);
  expect(image.headers()["content-type"], path).toBe("image/png");
  const body = await image.body();
  expect([body.readUInt32BE(16), body.readUInt32BE(20)], path).toEqual([1200, 630]);
  return { url, body };
}

test("a shared link shows a picture of its own", async ({ page, request }) => {
  const seen = new Map<string, Buffer>();
  for (const path of ["/", "/evals", "/start", "/car", "/daily", "/daily/2026-12-20", "/was-that-legal", "/was-that-legal/jump-start", "/was-that-legal/rant-on-the-radio", "/connect", "/answer/halo", "/answer/race-distance-2027", "/answer/no.answer"]) {
    seen.set(path, (await preview(page, request, path)).body);
  }
  expect(new Set([...seen.values()].map((b) => b.toString("base64"))).size).toBe(seen.size);
  await page.goto("/answer/halo");
  await expect(page.locator('meta[property="og:title"]')).toHaveAttribute("content", /\?$/); // its question
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the evals page and an opened answer fit", async ({ page }) => {
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    await page.goto("/evals");
    await page.getByRole("button", { name: /^All/ }).click();
    expect(await fits()).toBe(true);
    await page.goto("/answer/drivers-per-season");
    await page.getByText("How this was answered").click();
    expect(await fits()).toBe(true);
  });
});

test("no line tells similar questions from the same ones", async ({ page }) => {
  await page.goto("/evals#decisions");
  const figure = page.locator(".same-question");
  const line = page.getByRole("slider");
  await expect(line).toHaveAttribute("aria-valuetext", /^0\.90: \d+ recognised, \d+ mixed up$/);
  await line.fill("0.98");
  await expect(figure).toContainText("0 wrong answers");
  await line.fill("0.7");
  await expect(figure).toContainText("but not the same question"); // the closest pair of those
  await figure.getByRole("img").hover({ position: { x: 3, y: 3 } }); // no dot there
  await expect(figure).toContainText("but not the same question");
});

test("visitors judge the answers that were planted for the judge", async ({ page }) => {
  await page.goto("/evals#judge");
  const seat = page.locator(".judge-seat");
  const total = await seat.locator(".seat-sheet").count();
  for (let i = 0; i < total; i++) {
    await seat.getByRole("button", { name: "Something is wrong" }).click();
    const said = seat.getByRole("status");
    await expect(said).toHaveText(/Nobody touched this one|You saw it\./);
    await expect(seat.locator("[data-shown] mark")).toHaveCount((await said.textContent())!.includes("You saw it") ? 1 : 0);
    if (i < total - 1) await seat.getByRole("button", { name: "Next answer" }).click();
  }
  const planted = Number(/(\d+) of \d+ for you/.exec((await seat.getByRole("status").textContent())!)![1]);
  expect(planted).toBeGreaterThan(0);
  expect(planted).toBeLessThan(total); // some were untouched
  await seat.getByRole("button", { name: "Start again" }).click();
  await expect(seat.getByRole("button", { name: "The rule backs all of it" })).toBeFocused();
});
