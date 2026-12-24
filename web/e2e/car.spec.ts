import type { Page } from "@playwright/test";
import { expect, listening, test } from "./fixtures";

const picture = (page: Page) => page.locator(".car-picture canvas");
const row = (page: Page, name: string) => page.getByRole("list", { name: "Sizes and masses" }).getByRole("listitem").filter({ hasText: name });

/** Wait until the scene has drawn: its labels are there. */
const drawn = (page: Page) => expect(page.locator(".car-labels span").first()).toHaveCSS("opacity", /^(1|0\.9\d*)$/);

test("every size leads to its rule, and 2027 shows its own", async ({ page }) => {
  await page.goto("/");
  await listening(page);
  await page.getByRole("link", { name: "The boxes a car has to fit in" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("The car in numbers");
  await expect(row(page, "Wheelbase")).toContainText("3,400 mm");
  await expect(row(page, "Wheelbase").getByRole("link")).toHaveAttribute("href", "/regulations/technical/C2.3.3");
  await expect(row(page, "Car and driver")).toContainText("724 kg");

  await drawn(page);
  const before = await picture(page).screenshot();
  await page.getByRole("button", { name: "2027" }).click();
  await expect(row(page, "Plank, length").getByRole("strong")).toHaveText("2,320");
  await expect(page).toHaveURL("/car?season=2027");
  expect((await picture(page).screenshot()).equals(before), "the picture shows the new sizes").toBe(false);

  await row(page, "Plank, length").getByRole("button").click();
  await expect(row(page, "Plank, length")).toContainText("The board under the car");
});

test("a box is built step by step from the rule's instructions", async ({ page }) => {
  await page.goto("/car?view=boxes");
  await page.getByRole("button", { name: "Rear wing profiles" }).click();
  const box = page.getByRole("region", { name: "Rear wing profiles" });
  await expect(box).toContainText("465 × 1,150 × 155 mm");
  await expect(box.getByRole("link", { name: "Art. C3.11.1" })).toHaveAttribute("href", "/regulations/technical/C3.11.1");
  await expect(page).toHaveURL("/car?box=rw-profiles");

  await box.getByRole("button", { name: "Build it, step by step" }).click();
  await expect(box).toContainText("Step 1 of 2");
  await expect(box).toContainText("Take a block 465 mm long");
  await box.getByRole("button", { name: "Pause" }).click();
  const block = await picture(page).screenshot();
  await box.getByRole("button", { name: "Next" }).click();
  await expect(box).toContainText("Cut off everything below a plane.");
  await expect(async () => expect((await picture(page).screenshot()).equals(block)).toBe(false)).toPass();
  await box.getByRole("button", { name: "Done" }).click();
  await expect(box.getByRole("button", { name: "Build it, step by step" })).toBeVisible();
  await expect(box.getByRole("link", { name: "Appendix C2" })).toHaveAttribute("href", /Appendix/);

  await box.getByRole("button", { name: /All 41 boxes/ }).click();
  await expect(page).toHaveURL("/car?view=boxes");
});

test("a box can be picked in the picture, and sent to someone", async ({ page }) => {
  await page.goto("/car?box=plank&season=2027");
  await expect(page.getByRole("region", { name: "Plank" })).toContainText("It starts 300 mm further back.");
  await expect(page).toHaveTitle(/^Plank: the box it has to fit in/);
  await drawn(page);
  const { x, y, width, height } = (await picture(page).boundingBox())!;
  await page.mouse.click(x + width - 20, y + height - 20); // beside the car: back to all of them
  await expect(page.getByRole("heading", { name: "Changed in 2027" })).toBeVisible();
  await page.mouse.click(x + width * 0.68, y + height * 0.48);
  await expect(page.locator(".car-box h2")).toBeVisible();
  await expect(page).toHaveURL(/\/car\?box=[a-z-]+&season=2027$/);
});

test("rules and changes lead to the boxes", async ({ page }) => {
  await page.goto("/regulations/changes");
  await page.getByRole("link", { name: "See which of its sizes change" }).click();
  await expect(page).toHaveURL("/car?view=boxes&season=2027");
  await expect(page.getByRole("button", { name: "2027" })).toHaveAttribute("aria-pressed", "true");
});

test("without 3D, the text still says it all", async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  await page.goto("/car");
  await expect(page.locator(".car-picture")).toHaveCount(0);
  await expect(row(page, "Width").first()).toContainText("1,900 mm");
  await page.getByRole("button", { name: "Boxes" }).click();
  await page.getByRole("button", { name: "Floor body" }).click();
  await expect(page.getByRole("region", { name: "Floor body" })).toContainText("356.4 litres");
  await expect(page.getByRole("button", { name: "Build it, step by step" })).toHaveCount(0);
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the picture stays while the text scrolls, and a picked box comes into view", async ({ page }) => {
    await page.goto("/car?view=boxes");
    await page.getByRole("button", { name: "Rear wing endplate" }).click();
    await expect(page.locator(".car-box h2")).toBeInViewport();
    await expect(picture(page)).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
});
