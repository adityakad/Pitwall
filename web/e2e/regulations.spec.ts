import { readFileSync } from "node:fs";
import type { RawRulebook } from "../lib/rulebook";
import { ask, expect, test } from "./fixtures";

const rulebook = JSON.parse(readFileSync("public/rulebook.json", "utf8")) as RawRulebook;

test("the whole rulebook is one block per rule, and each block opens its rule", async ({ page }) => {
  await page.goto("/regulations");
  await expect(page.getByRole("heading", { level: 2 })).toHaveCount(6);
  const total = Number((await page.locator(".lede").innerText()).match(/([\d,]+) rules/)![1].replace(",", ""));
  const blocks = page.locator(".cells > i");
  await expect(blocks).toHaveCount(total);

  // one number for each kind of block, which also picks them out
  const reworded = page.getByRole("button", { name: /reworded/ });
  await expect(page.locator(".cells > .amended")).toHaveCount(parseInt(await reworded.innerText()));
  await reworded.click();
  await expect(reworded).toHaveAttribute("aria-pressed", "true");
  await expect(blocks.first()).toHaveCSS("opacity", (await blocks.first().getAttribute("class")) === "amended" ? "1" : "0.28");
  await reworded.click();

  const { rules } = rulebook.sections[1].chapters.find((c) => c.id === "B5")!;
  const at = rules.findIndex(([id]) => id === "sporting:B5.2.2");
  const block = page.locator('[data-chapter="sporting:B5"] .cells > i').nth(at);
  await block.hover();
  await expect(page.locator(".wall-tip")).toHaveText(/B5\.2\.2.*Reworded in 2027/);
  await block.click();
  await expect(page).toHaveURL(/\/regulations\/sporting\/B5\.2\.2@2027$/);
});

test("a chapter on the wall opens on the contents page", async ({ page }) => {
  await page.goto("/regulations");
  await page.getByRole("link", { name: /^B5 Total time classified sessions ?: \d+ rules, \d+ of them different in 2027$/ }).click();
  await expect(page).toHaveURL(/\/regulations\/sporting\?chapter=b5#b5$/);
  await expect(page.getByRole("link", { name: /B5\.2\.2\s+Prior to the scheduled start/ })).toBeVisible();
});

test("browse from the sections to an article and between its versions", async ({ page }) => {
  await page.goto("/regulations");
  await expect(page.getByRole("heading", { name: "The whole rulebook" })).toBeVisible();
  await page.getByRole("region", { name: "Sporting Regulations" }).getByRole("link", { name: /2027\s*Issue 02/ }).click();

  await expect(page).toHaveURL(/\/regulations\/sporting$/);
  await page.getByText("ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)").click();
  // clauses without their own heading are listed by their opening words
  await page.getByRole("link", { name: /B5\.2\.2\s+Prior to the scheduled start/ }).click();

  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Art\. B5\.2\.2\s*Reconnaissance Lap\(s\)/);
  await expect(page.locator(".badge.current")).toHaveText("Current rule, until the end of 2027");
  // the PDF's line wrapping is undone, list items stay separate
  await expect(page.locator(".entry-text p")).toHaveCount(2);
  await expect(page.getByRole("link", { name: /Open in the official PDF/ })).toHaveAttribute(
    "href",
    /sporting\.pdf#page=96$/,
  );

  // the tabs go through the seasons; the text of 2026 returns in 2028
  const seasons = page.getByRole("navigation", { name: "Seasons" });
  await expect(seasons.getByRole("link")).toHaveText([/2026\s*no longer in force/, /2027\s*in force, 2 edits/, /2028 on\s*2026 text returns/]);
  await seasons.getByRole("link", { name: /2026/ }).first().click();
  await expect(page).toHaveURL(/\/regulations\/sporting\/B5\.2\.2$/);
  await expect(page.locator(".badge.gone")).toHaveText("No longer in force: 2026 only");

  await page.getByRole("link", { name: /Art\. B5\.2\.3/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Art. B5.2.3");
});

test("either season's rulebook can be browsed", async ({ page }) => {
  await page.goto("/regulations");
  await page.getByRole("region", { name: "Sporting Regulations" }).getByRole("link", { name: /2027\s*Issue 02/ }).click();
  await expect(page).toHaveURL(/\/regulations\/sporting$/);
  await expect(page.locator(".lede")).toContainText("2027 F1 Regulations - Section B [Sporting], Issue 02");
  await page.getByText("ARTICLE B8: CAR & COMPONENT LIMITATIONS").click();
  await expect(page.getByRole("link", { name: /B8\.2\.7/ })).toContainText("Renumbered");
  await page.getByText("ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)").click();
  await expect(page.getByRole("link", { name: /B5\.2\.2/ })).toContainText("Reworded");
  await expect(page.getByRole("link", { name: /B5\.2\.1/ })).not.toContainText("Reworded");

  await page.getByRole("navigation", { name: "Season" }).getByRole("link", { name: /2026/ }).click();
  await expect(page).toHaveURL(/\/regulations\/sporting\?season=2026$/);
  await expect(page.locator(".lede")).toContainText("Issue 09");
  await page.getByText("ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS (TTCS)").click();
  await expect(page.getByRole("link", { name: /B5\.2\.2/ })).toContainText("Until 2026");
  await expect(page.getByRole("link", { name: /B5\.2\.1/ })).not.toContainText("Until");
});

test("an article says what the other rulebook has of it", async ({ page }) => {
  await page.goto("/regulations/technical/C2.3.3");
  await expect(page.getByRole("link", { name: "the same in 2026 (Issue 21, page 13) ↗" })).toHaveAttribute("href", /#page=13$/);
  await expect(page.getByRole("navigation", { name: "Seasons" })).toHaveCount(0);

  await page.goto("/regulations/sporting/B8.2.4");
  const seasons = page.getByRole("navigation", { name: "Seasons" });
  await expect(seasons.getByRole("listitem")).toHaveText([/2026\s*no longer in force/, /2027 on\s*part of another article/]);
  await expect(seasons.getByRole("link", { name: "Read it" })).toHaveAttribute("href", "/regulations/sporting/B8.2.7@2027");
});

test("a cited table row keeps its column names, and opens marked in the table", async ({ page }) => {
  await page.goto("/");
  await ask(page, "How many sets of softs on a sprint weekend?");
  const row = page.locator(".citation .quote-row");
  await expect(row.locator("strong")).toHaveText("Soft Specification");
  await expect(row.locator("dl > div").nth(1)).toHaveText(/Alternative Format Competition\s*6/);

  await page.getByRole("link", { name: "Read the full article" }).click();
  await expect(page.getByRole("columnheader")).toHaveCount(3);
  await expect(page.locator("tr#quote")).toHaveText(/Soft Specification\s*8\s*6/);
  await expect(page.locator(".quote-missing")).toHaveCount(0);
});

test("search jumps to article numbers and finds topics", async ({ page }) => {
  await page.goto("/regulations");
  const box = page.getByRole("searchbox");
  await box.fill("Art. B5.2.2");
  await box.press("Enter");
  await expect(page).toHaveURL(/\/regulations\/search\?q=Art\.\+B5\.2\.2/);
  const first = page.locator(".results > li").first();
  await expect(first.locator(".badge.current")).toHaveText("Article number");

  await page.getByRole("searchbox").fill("reconnaissance");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("status")).toHaveText("Results for “reconnaissance”");
  await expect(page.locator(".results > li")).toHaveCount(2);

  await page.goto("/regulations/search?q=qwertyuiop");
  await expect(page.getByRole("status")).toHaveText("Nothing found for “qwertyuiop”.");
});

test("an article page hands its question to the chat without sending it", async ({ page }) => {
  // about the text it shows, also when that is over
  const ask = page.getByRole("link", { name: "Ask PitWall about this article" });
  await page.goto("/regulations/sporting/B5.2.2");
  await expect(ask).toHaveAttribute("href", /Sporting(%20|\+)Regulations(%20|\+)as(%20|\+)it(%20|\+)was(%20|\+)in(%20|\+)2026\.$/);
  await page.goto("/regulations/sporting/B5.2.2@2027");
  await ask.click();
  await expect(page).toHaveURL(/\/$/); // ?ask= is cleared once read
  await expect(page.getByLabel("Question")).toHaveValue("Explain Art. B5.2.2 of the Sporting Regulations.");
  await expect(page.getByLabel("Question")).toBeFocused();
  await expect(page.locator(".message")).toHaveCount(0);
});

test("unknown articles and pages say so", async ({ page }) => {
  await page.goto("/regulations/sporting/B99.1");
  await expect(page.getByRole("heading", { name: "Not in the regulations" })).toBeVisible();
  await expect(page.locator('head meta[name="robots"]')).toHaveAttribute("content", /noindex/);

  const response = await page.goto("/no-such-page");
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test("pages fit the screen", async ({ page }) => {
    for (const path of ["/", "/regulations", "/regulations/sporting", "/regulations/sporting/B5.2.2@2027", "/regulations/sporting/B6.2.4", "/regulations/sporting/B8.2.4", "/regulations/changes"]) {
      await page.goto(path);
      await expect(page.locator("main")).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, `${path} scrolls sideways`).toBeLessThanOrEqual(0);
    }
  });

  test("a conversation fits the screen", async ({ page }) => {
    await page.goto("/");
    await ask(page);
    await expect(page.locator(".citation")).toHaveCount(2);
    await expect(page.getByRole("button", { name: "History" })).toBeVisible();
    // the page itself never scrolls, so look for anything past the right edge
    const outside = await page.evaluate(() =>
      [...document.querySelectorAll(".topbar *, .thread *, .composer *")]
        .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 0.5)
        .map((el) => el.className || el.tagName),
    );
    expect(outside).toEqual([]);
  });
});
