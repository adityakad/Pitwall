import { expect, test } from "./fixtures";

const canonical = "link[rel=canonical]";

test("search engines get the pages, each at one address", async ({ page, request, baseURL }) => {
  const robots = await (await request.get("/robots.txt")).text();
  expect(robots).toContain("Disallow: /regulations/search");
  expect(robots).toContain(`Sitemap: ${baseURL}/sitemap.xml`);
  const map = await (await request.get("/sitemap.xml")).text();
  expect(map.match(/<loc>/g)!.length).toBeGreaterThan(2700);
  expect(map).toContain(`<loc>${baseURL}/regulations/sporting?season=`);

  // the quote to mark, a filter and a question to send don't make another page
  for (const [path, address] of [
    ["/?ask=How%20wide%20is%20the%20car%3F", "/"],
    ["/regulations/sporting/B5.2.2?quote=forty", "/regulations/sporting/B5.2.2"],
    ["/regulations/changes?section=sporting", "/regulations/changes"],
    ["/evals", "/evals"],
  ]) {
    await page.goto(path);
    await expect(page.locator(canonical)).toHaveCount(1);
    const href = (await page.locator(canonical).getAttribute("href"))!;
    expect(new URL(href).pathname + new URL(href).search).toBe(address);
  }

  // but another season's contents are
  await page.goto("/regulations/sporting?season=2027");
  await expect(page).toHaveTitle("2027 F1 Sporting Regulations · PitWall");
  await expect(page.locator(canonical)).toHaveAttribute("href", /\/regulations\/sporting(\?season=2027)?$/);
  await expect(page.locator('meta[name="description"]')).toHaveAttribute("content", /^Every article of the 2027 FIA/);

  await page.goto("/regulations/search?q=reconnaissance");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex");
});
