import { ask, expect, pressJump, test } from "./fixtures";

test("what changes: from the front page to the exact words, and to the article", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Changes" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What changed in 2027");
  await expect(page.getByText("5 rules: 3 reworded, 1 renumbered and 1 removed.")).toBeVisible();
  const change = page.locator(".change", { hasText: "B5.2.2" });
  await expect(change.locator("del")).toHaveText("forty (40)");
  await expect(change.locator("ins")).toHaveText(["fifty (50)", /^i\. Each driver may complete/]);
  await expect(change.locator(".badge")).toHaveText("2027 only");
  await expect(change.getByRole("link", { name: "See 1 more edit in the full text" })).toBeVisible();
  // a rule that only gets another number is listed apart; one that goes says where its text went
  await expect(page.locator(".moved li")).toHaveText(/B8\.2\.9 → B8\.2\.7/);
  await expect(page.locator(".change", { hasText: "B8.2.4" })).toContainText(/Removed.*is now in Art\. B8\.2\.7/);

  await change.getByRole("link", { name: /B5\.2\.2/ }).click();
  await expect(page).toHaveURL(/B5\.2\.2@2027\?compare=yes$/);
  await expect(page.locator(".entry-text ins").first()).toHaveText("fifty (50)");
});

test("the changes can be read by season, by document and by part of the car", async ({ page }) => {
  await page.goto("/regulations/changes");
  const board = page.getByRole("table", { name: "Numbers that change, by season" });
  const power = board.getByRole("row", { name: /Electric motor power/ });
  await expect(power.locator("td.now strong")).toHaveText("375");
  const car = page.locator(".changes-car canvas");
  await expect(car).toBeVisible();

  await page.getByRole("list", { name: "Changes by part of the car" }).getByRole("link", { name: "Power unit 1" }).click();
  await expect(page).toHaveURL(/changes\?part=power-unit$/);
  await expect(page.getByRole("heading", { name: "Power unit in 2027" })).toBeVisible();
  await expect(page.locator(".change")).toHaveText([/C5\.2\.7/]);

  const show = page.getByRole("navigation", { name: "Show" });
  await show.getByRole("link", { name: "Sporting" }).click();
  await expect(page.locator(".change")).toHaveText([/B5\.2\.2/, /B8\.2\.4/]);

  await page.getByRole("navigation", { name: "Season" }).getByRole("link", { name: /2028/ }).click();
  await expect(page).toHaveURL(/season=2028$/);
  await expect(power.locator("td.now strong")).toHaveText("400");
  await expect(page.locator(".change .badge")).toHaveText("Earlier text returns");
  await page.locator(".change").getByRole("link", { name: /B5\.2\.2/ }).click();
  await expect(page).toHaveURL(/B5\.2\.2\?season=2028$/);
});

test("the rules that change light up on the car", async ({ page }) => {
  await page.goto("/regulations/changes");
  const car = page.locator(".changes-car canvas");
  await expect(async () => {
    // amber is the only colour there: more red than blue by far
    const amber = await car.evaluate((canvas: HTMLCanvasElement) => {
      const copy = Object.assign(document.createElement("canvas"), { width: canvas.width, height: canvas.height });
      const context = copy.getContext("2d")!;
      return new Promise<number>((done) =>
        requestAnimationFrame(() => {
          context.drawImage(canvas, 0, 0);
          const { data } = context.getImageData(0, 0, copy.width, copy.height);
          let n = 0;
          for (let i = 0; i < data.length; i += 4) if (data[i + 3] > 40 && data[i] - data[i + 2] > 60) n++;
          done(n);
        }),
      );
    });
    expect(amber).toBeGreaterThan(20);
  }).toPass();
});

test("the marks can be switched off, and a season that brings a text back says so", async ({ page }) => {
  // the rule in force is read as it stands, until the marks are asked for
  await page.goto("/regulations/sporting/B5.2.2@2027");
  await expect(page.locator(".entry-text del")).toBeHidden();
  await page.getByRole("checkbox", { name: /Compared with 2026/ }).check();
  await expect(page.locator(".entry-text del")).toBeVisible();
  await page.getByRole("checkbox", { name: /Compared with 2026/ }).uncheck();
  await expect(page.locator(".entry-text del")).toBeHidden();
  await expect(page.locator(".compare")).toContainText("new words and words that");
  await expect(page.locator(".compare del")).toBeVisible(); // it still says what the marks would show
  await expect(page.locator(".entry-text p").first()).toHaveText(/the exit opens fifty \(50\) minutes early/, {
    useInnerText: true,
  });

  await page.getByRole("navigation", { name: "Seasons" }).getByRole("link", { name: /2028/ }).click();
  await expect(page).toHaveURL(/B5\.2\.2\?season=2028$/);
  await expect(page.getByRole("checkbox", { name: /Compared with 2027/ })).toBeChecked();
  await expect(page.locator(".entry-text del")).toHaveText("fifty (50)");
  await expect(page.locator(".badge.future")).toHaveText("Approved change: from 2028");
});

test("the palette opens with the keyboard and goes to an article, a part or a search", async ({ page }) => {
  await page.goto("/regulations");
  await pressJump(page);
  const box = page.getByRole("combobox");
  await expect(box).toBeFocused();
  await box.fill("b5.2.2");
  await expect(page.getByRole("option").first()).toHaveText(/B5\.2\.2\s*Reconnaissance Lap/);
  await expect(page.getByRole("option").first()).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("option").nth(1)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/regulations\/sporting\/B5\.2\.2@2027$/); // the rule in force
  await expect(page.getByRole("dialog")).toBeHidden();

  await page.getByRole("button", { name: "Jump to an article" }).click();
  await box.fill("gearbox");
  await page.getByRole("option", { name: /Gearbox.*Part of the car/ }).click();
  await expect(page.locator(".part-card")).toContainText("Gearbox");
  await expect(page).toHaveURL(/\/$/);

  await pressJump(page);
  await box.fill("reconnaissance");
  await page.getByRole("option", { name: "Search the text for “reconnaissance”" }).click();
  await expect(page.locator(".results > li")).toHaveCount(2);

  await pressJump(page);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("asking from the palette fills the question in, also when a conversation is open", async ({ page }) => {
  await page.goto("/");
  await ask(page);
  await expect(page.locator(".citation")).toHaveCount(2);
  await pressJump(page);
  await page.getByRole("combobox").fill("can a car reverse in the pit lane");
  await page.getByRole("option", { name: /^Ask PitWall/ }).click();
  await expect(page.getByLabel("Question")).toHaveValue("can a car reverse in the pit lane");
  await expect(page.locator(".message")).toHaveCount(0);
});

test("a defined term explains itself to the pointer and the keyboard", async ({ page }) => {
  await page.goto("/regulations/sporting/B5.2.2");
  const term = page.getByRole("link", { name: "Pit Lane", exact: true }).first();
  const card = page.getByRole("tooltip");
  await term.hover();
  await expect(card).toContainText("section of track between the Pit Entry Road");
  await card.getByRole("link", { name: "Defined in Appendix B1" }).hover(); // it stays while pointed at
  await expect(card).toBeVisible();
  await page.mouse.move(5, 5);
  await expect(card).toBeHidden();

  await term.focus();
  await expect(card).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(card).toBeHidden();
  await expect(term).toHaveAttribute("href", "/regulations/sporting/Appendix%20B1%3Apit-lane");
});

test("an article shows its links, its place and the rules closest to it", async ({ page }) => {
  await page.goto("/regulations/sporting/B5.2.2");
  await expect(page.locator(".entry-text").getByRole("link", { name: "B5.2.1" })).toHaveAttribute(
    "href",
    "/regulations/sporting/B5.2.1",
  );
  const place = page.getByRole("complementary", { name: "Where this rule belongs" });
  await expect(place.locator(".closest li")).toHaveCount(5);
  await expect(place.locator(".place-labels .here")).toHaveText("B5.2.2");

  await page.goto("/regulations/technical/C2.3.3");
  await expect(place.getByRole("button", { name: "Car" })).toHaveAttribute("aria-pressed", "true");
  await place.getByRole("button", { name: "Map" }).click();
  await expect(place.locator(".place-labels .here")).toHaveText("C2.3.3");
});

test("an answer can be shared as a link that anyone can open", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await ask(page);
  await page.getByRole("button", { name: "Share answer" }).click();
  await expect(page.getByRole("button", { name: "Link copied" })).toBeVisible();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  expect(link).toMatch(/^http:\/\/localhost:\d+\/answer\/[\w.-]+$/);

  const response = await page.goto(link);
  expect(response?.headers()["x-robots-tag"]).toBe("noindex"); // for the people it was sent to
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("When is the pit lane exit opened before the race?");
  await expect(page.getByText("Answered by PitWall on 22 December 2026")).toBeVisible();
  await expect(page.locator(".citation")).toHaveCount(2);
  await expect(page.locator(".citation .verified").first()).toHaveText("Checked word for word");
  await page.getByRole("link", { name: "Ask your own question" }).click();
  await expect(page.getByRole("heading", { name: /This car is made of rules/ })).toBeVisible();

  await page.goto(`${link}x`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Not a PitWall answer");
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test("the first tap on a term explains it, and stays on the page", async ({ page }) => {
    await page.goto("/regulations/sporting/B5.2.2");
    await page.getByRole("link", { name: "Pit Lane", exact: true }).first().tap();
    const card = page.getByRole("tooltip");
    await expect(card).toBeVisible();
    const box = (await card.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
    await expect(page).toHaveURL(/B5\.2\.2$/);
    await page.locator("h1").tap();
    await expect(card).toBeHidden();
  });

  test("the palette fits", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Jump to an article" }).tap();
    await page.getByRole("combobox").fill("power unit");
    await expect(page.getByRole("option").nth(5)).toBeVisible();
    const box = (await page.getByRole("dialog").boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(390);
  });
});
