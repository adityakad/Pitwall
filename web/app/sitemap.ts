import type { MetadataRoute } from "next";
import type { RawAtlas } from "@/lib/atlas";
import { EXAMPLES } from "@/lib/legal/ruling";
import { LOG, issueHref } from "@/lib/log";
import { entryHref, sectionHref } from "@/lib/regulations";
import type { RawRulebook } from "@/lib/rulebook";
import { NEWEST } from "@/lib/season";
import { SITE } from "@/lib/site";
import atlas from "@/public/atlas.json";
import rulebook from "@/public/rulebook.json";

const PAGES = ["", "/regulations", "/regulations/changes", "/regulations/log", "/car", "/start", "/daily", "/was-that-legal", ...EXAMPLES.map((e) => `/was-that-legal/${e.slug}`), "/evals", "/connect"];

/** Every page there is, from files that are part of the site: the API can be asleep. */
export default function sitemap(): MetadataRoute.Sitemap {
  const { sections } = rulebook as unknown as RawRulebook;
  const contents = sections.flatMap(({ key, books }) => books.map(({ season }) => sectionHref(key, season)));
  // Texts for seasons without a rulebook yet are left out: some only repeat an earlier one, whose
  // page opens instead. The page of changes links to them.
  const rules = (atlas as unknown as RawAtlas).entries
    .map(([id]) => id)
    .filter((id) => Number(/@(\d{4})$/.exec(id)?.[1] ?? 0) <= NEWEST)
    .map((id) => entryHref(id));
  return [...PAGES, ...contents, ...LOG.map((i) => issueHref(i.slug)), ...rules].map((path) => ({ url: SITE + path }));
}
