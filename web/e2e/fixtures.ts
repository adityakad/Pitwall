import { type Locator, type Page, test as base, expect } from "@playwright/test";

/** Every test fails on a JavaScript error or console error in the page (failed requests that a
 * test provokes on purpose, like a 429, are reported by the browser as console errors too, so
 * "Failed to load resource" lines are left out). */
export const test = base.extend<{ pageErrors: string[] }>({
  pageErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("pageerror", (err) => errors.push(err.message));
      page.on("console", (msg) => {
        if (msg.type() === "error" && !msg.text().startsWith("Failed to load resource")) {
          errors.push(msg.text());
        }
      });
      await use(errors);
      expect(errors, "errors in the page").toEqual([]);
    },
    { auto: true },
  ],
});

/** Until the page listens: a key or click that comes while it still starts is lost. */
export async function listening(page: Page) {
  await expect(page.getByRole("button", { name: "Jump to an article" })).toHaveAttribute("aria-keyshortcuts", /Control\+K/);
}

/** Where something is, once it is shown: a page's content first comes in a hidden container, and in
 * there it has no place. */
export async function boxOf(thing: Locator) {
  await expect(thing).toBeVisible();
  return (await thing.boundingBox())!;
}

export async function pressJump(page: Page) {
  await listening(page);
  await page.keyboard.press("Control+k");
}

/** A question the page doesn't suggest, so it goes to the API. */
export const LIVE_QUESTION = "When does the pit lane exit open for the race?";

export async function ask(page: Page, question = LIVE_QUESTION) {
  await listening(page);
  await page.getByLabel("Question").fill(question);
  await page.getByLabel("Question").press("Enter");
}

export { expect };
