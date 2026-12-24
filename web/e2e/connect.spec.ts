import { expect, listening, test } from "./fixtures";

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("link", { name: "Use PitWall inside Claude or ChatGPT" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Put your assistant on the pit wall radio");
  await listening(page);
});

test("each tool opens with a recorded reply, and Send makes the real call", async ({ page }) => {
  const reply = page.locator(".radio-reply");
  const text = page.getByRole("region", { name: "What the assistant gets" });
  await expect(reply).toContainText("Recorded earlier");
  await expect(text).toContainText("speed limit of 80km/h");

  await page.getByRole("button", { name: "Compare seasons" }).click();
  await expect(text).toContainText("290km");
  await page.getByRole("button", { name: "Read a rule" }).click();
  await expect(text).toContainText("Art. B8.2.2");

  const article = page.getByRole("textbox", { name: "Article number" });
  await article.fill("B5.2.2");
  await article.press("Enter");
  await expect(reply).toContainText(/Live, in \d+ ms/);
  await expect(text).toContainText("Art. B5.2.2: Reconnaissance Lap(s)");
});

test("a wrong number is explained, and a server that fails says so", async ({ page }) => {
  await page.getByRole("button", { name: "Read a rule" }).click();
  const article = page.getByRole("textbox", { name: "Article number" });
  await article.fill("B99");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".radio-reply")).toContainText("The tool says what was wrong");
  await expect(page.locator(".radio-text")).toHaveText("There is no 'B99' in the rules. ");
  await article.fill("B500");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".radio-reply")).toContainText("No answer. The server may still be starting");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.locator(".radio-reply")).toContainText("Recorded earlier");
});

test("pointing along the wave follows the text", async ({ page }) => {
  await page.locator(".radio-text").scrollIntoViewIfNeeded();
  const wave = (await page.locator(".radio-wave").boundingBox())!;
  await page.mouse.move(wave.x + wave.width - 2, wave.y + wave.height / 2);
  await expect(page.locator(".radio-text .spoken").last()).toBeInViewport();
  expect(await page.locator(".radio-text").evaluate((el) => el.scrollTop)).toBeGreaterThan(100);
  await page.mouse.move(wave.x, wave.y - 60);
  await expect(page.locator(".radio-text .spoken")).toHaveCount(0);
});

test("the address and the settings can be copied", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const copied = () => page.evaluate(() => navigator.clipboard.readText());
  await page.getByRole("button", { name: "Copy the address" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const address = await copied();
  expect(address).toMatch(/^http.*\/mcp$/);

  await page.getByText("VS Code", { exact: true }).click();
  await page.getByRole("button", { name: "Copy the settings for VS Code" }).click();
  await expect.poll(copied).toContain('"servers"');
  expect(JSON.parse(await copied()).servers.pitwall).toEqual({ type: "http", url: address });

  await page.getByText("The same call from a terminal").click();
  await page.getByRole("button", { name: "Copy the command", exact: true }).click();
  await expect.poll(copied).toContain(`curl ${address}`);
});
