import { expect, it } from "vitest";
import { SECTIONS } from "@/lib/sections";
import { SEASON } from "@/lib/season";
import { SITE } from "@/lib/site";
import atlas from "@/public/atlas.json";
import robots from "./robots";
import sitemap from "./sitemap";

const urls = sitemap().map((page) => page.url);

it("lists every page once, at its own address", () => {
  expect(new Set(urls).size).toBe(urls.length);
  expect(urls.every((url) => url.startsWith(SITE))).toBe(true);
  expect(urls).toContain(SITE); // the front page, as its canonical address is written
  expect(urls).toContain(`${SITE}/evals`);
  expect(urls).toContain(`${SITE}/regulations/technical/C3.10.2`);
  expect(urls).toContain(`${SITE}/regulations/sporting/${encodeURIComponent("Appendix B1:pit-lane")}`);
});

it("has the contents of each section for both seasons", () => {
  const contents = urls.filter((url) => SECTIONS.some(({ key }) => new RegExp(`/regulations/${key}(\\?|$)`).test(url)));
  expect(contents).toHaveLength(12);
  expect(contents).not.toContain(`${SITE}/regulations/sporting?season=${SEASON}`); // that is the plain address
});

it("has nearly every rule, and none for a season without a rulebook", () => {
  const rules = urls.filter((url) => /\/regulations\/[a-z-]+\/./.test(url));
  expect(rules.length).toBeGreaterThan(atlas.entries.length * 0.95);
  expect(rules.some((url) => /@202[89]/.test(url))).toBe(false);
});

it("keeps crawlers out of searches and questions, which have no end", () => {
  const { rules, sitemap: at } = robots();
  expect(rules).toMatchObject({ allow: "/", disallow: ["/regulations/search", "/*?ask="] });
  expect(at).toBe(`${SITE}/sitemap.xml`);
});
