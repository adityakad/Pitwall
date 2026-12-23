// Records docs/demo.webp, the short film in the README, from a running site and its API (the
// question is a prepared one, so it costs no Gemini call):
//   node e2e/record.mjs http://localhost:3100 ../docs/demo.webp      (needs ffmpeg)
// Time in the page is stopped and moved on frame by frame, so it runs smoothly on any machine.

import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const [site = "http://localhost:3100", out = "../docs/demo.webp"] = process.argv.slice(2);
const FPS = 12;
const QUESTION = "How many drivers can a team use in a season?";

const frames = mkdtempSync(join(tmpdir(), "pitwall-demo-"));
const browser = await chromium.launch({ args: ["--enable-unsafe-swiftshader"] });
const page = await browser.newPage({ viewport: { width: 1100, height: 640 }, colorScheme: "dark" });
await page.clock.install();
await page.goto(site);
await page.locator(".jump[aria-keyshortcuts]").waitFor();
await page.waitForTimeout(1500);
await page.clock.pauseAt(new Date(Date.now() + 2000));

let count = 0;
/** Film for this many seconds; `act` runs before each frame, with how far along it is (0 to 1). */
async function film(seconds, act) {
  const total = Math.round(seconds * FPS);
  for (let i = 1; i <= total; i++) {
    await act?.(i / total);
    await page.clock.runFor(1000 / FPS);
    await page.screenshot({ path: join(frames, `${String(count++).padStart(4, "0")}.png`) });
  }
}
/** Go to a page from the header. Its loading needs the time in the page to pass, unfilmed. */
async function open(name, selector) {
  await page.getByRole("link", { name, exact: true }).click();
  for (let i = 0; i < 100 && !(await page.locator(selector).first().isVisible()); i++) {
    await page.clock.runFor(100);
    await page.waitForTimeout(50);
  }
}
const scrollTo = (selector, block) =>
  page.evaluate(([s, b]) => document.querySelector(s).scrollIntoView({ block: b, behavior: "instant" }), [selector, block]);

await film(1.6);
let typed = 0;
const input = page.getByLabel("Question");
await input.focus();
await film(1.8, async (t) => {
  const upTo = Math.round(t * QUESTION.length);
  await page.keyboard.type(QUESTION.slice(typed, upTo));
  typed = upTo;
});
await film(0.3);
await input.press("Enter");
await page.locator(".citation, .citations").first().waitFor();
await film(4.2);
await page.locator("details.how summary").click();
await scrollTo("details.how", "start");
await film(1.2);
for (const row of [1, 3]) {
  await page.locator(".how-found tbody tr").nth(row - 1).hover();
  await film(1.1);
}
await open("Changes", ".changes-car canvas");
await page.evaluate(() => {
  const below = document.querySelector("header").offsetHeight + 24;
  window.scrollBy({ top: document.querySelector(".season-links").getBoundingClientRect().top - below, behavior: "instant" });
});
await page.waitForTimeout(1500); // the car's points arrive
await film(3.6);
await open("Evals", ".bars");
await film(1.2);
await page.locator(".bars .bad").nth(1).hover();
await film(1);
await page.locator(".bars .bad").nth(1).click();
await film(1.8);
await browser.close();

execFileSync("ffmpeg", [
  "-y", "-loglevel", "error", "-framerate", String(FPS), "-i", join(frames, "%04d.png"),
  "-c:v", "libwebp_anim", "-lossless", "0", "-quality", "72", "-compression_level", "5", "-loop", "0", out,
]);
rmSync(frames, { recursive: true });
console.log(`${out}: ${count} frames`);
