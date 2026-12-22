import { test as base, expect } from "@playwright/test";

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

export { expect };
