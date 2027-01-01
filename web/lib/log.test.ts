import { readdirSync } from "node:fs";
import { describe, expect, it } from "vitest";
import rulebook from "@/public/rulebook.json";
import { type Changed, type Issue, LOG, anchorOf, changedRules, changesOf, chaptersOf, daysOf, issueName, issueOf, neighbours, pageOf, storyOf, tallyOf, whereabouts } from "./log";
import type { RawRulebook } from "./rulebook";

const { sections } = rulebook as unknown as RawRulebook;

describe("the log as it is", () => {
  it("has the rulebooks that the site shows as the latest of their season", () => {
    for (const { key, books } of sections) {
      for (const { season, pdf } of books) {
        const own = LOG.filter((i) => i.document === key && i.season === season);
        expect(own.reduce((a, b) => (b.number > a.number ? b : a)).url).toBe(pdf);
      }
    }
  });

  it("has a file with the changes of every issue that is compared, and its counts are right", async () => {
    const files = readdirSync("data/log").map((f) => f.replace(".json", ""));
    expect(files.sort()).toEqual(LOG.filter((i) => i.before).map((i) => i.slug).sort());
    for (const issue of LOG) {
      const changes = await changesOf(issue);
      for (const kind of ["amended", "new", "moved", "removed"] as const) {
        expect(changes.filter((c) => c.kind === kind).length, `${issue.slug} ${kind}`).toBe(issue[kind] ?? 0);
      }
      expect(!issue.before).toBe(!!issue.why);
      if (issue.before) expect(issueOf(issue.before)!.date <= issue.date).toBe(true);
    }
  });

  it("shows words for every change but a new number", async () => {
    for (const issue of LOG) {
      for (const c of await changesOf(issue)) {
        if (c.kind === "moved") expect(c.was, c.entry).toBeTruthy();
        else expect(c.words?.some((w) => w.change), `${issue.slug} ${c.entry}`).toBe(true);
      }
    }
  });

  it("tells each rule's story in issues that say the same", async () => {
    let told = 0;
    for (const { key, chapters } of sections) {
      for (const [id] of chapters[0].rules) {
        for (const { issue, kind, href } of storyOf(id)) {
          expect(issue.document).toBe(key);
          const found = (await changesOf(issue)).filter((c) => c.kind === kind && href.endsWith(`#${anchorOf(c.entry)}`));
          expect(found.length, `${id} in ${issue.slug}`).toBe(1);
          told += 1;
        }
      }
    }
    expect(told).toBeGreaterThan(50);
  });
});

it("names issues and counts what they changed", () => {
  expect(issueName(issueOf("2026-sporting-09")!)).toBe("2026 Sporting Regulations, Issue 09");
  expect(tallyOf({ amended: 50, new: 8, moved: 2, removed: 3 })).toBe("50 reworded, 8 new, 2 only renumbered and 3 removed");
  expect(tallyOf({ new: 1 })).toBe("1 new");
  expect(tallyOf({})).toBe("No rule says anything different");
  expect(changedRules({ amended: 50, new: 8, moved: 2, removed: 3 })).toBe(61);
});

const issue = (season: number, number: number, date: string, more: Partial<Issue> = {}): Issue => ({
  ...{ slug: `${season}-sporting-0${number}`, season, document: "sporting", number, date, url: "" },
  ...more,
});
const change = (kind: Changed["kind"], article: string, was?: string, more: Partial<Changed> = {}): Changed => ({
  ...{ kind, entry: `sporting:${article}`, article, page: 1, chapter: `ARTICLE ${article.split(".")[0]}: RACE` },
  ...(was && { was, before: `sporting:${was}` }),
  ...more,
});

it("puts the issues of a day together, and finds the ones beside an issue", () => {
  const [one, two, next] = [
    issue(2026, 1, "2024-10-17"),
    issue(2026, 2, "2026-06-01", { amended: 2, moved: 4 }),
    issue(2027, 1, "2026-06-01", { new: 3, before: "2026-sporting-02" }),
  ];
  const log = [two, next, one];
  expect(daysOf(log).map((d) => [d.date, d.issues.length, d.rules])).toEqual([["2024-10-17", 1, 0], ["2026-06-01", 2, 5]]);
  expect(neighbours(two, log)).toEqual({ earlier: one, later: undefined });
  expect(neighbours(next, log)).toEqual({ earlier: two, later: undefined });
});

it("lists chapters and rules in the order of the rulebook", () => {
  const appendix = { chapter: "APPENDIX B1: DEFINITIONS" };
  const chapters = chaptersOf([
    change("amended", "B10.1"),
    change("amended", "Appendix B1", undefined, appendix),
    change("amended", "B2.10"),
    change("moved", "B2.4", "B2.3"),
    change("removed", "B2.2"),
  ]);
  expect(chapters.map((c) => c.number)).toEqual(["B2", "B10", "Appendix B1"]);
  expect(chapters[0].changes.map((c) => c.article)).toEqual(["B2.2", "B2.10"]);
  expect(chapters[0].moved.map((c) => c.article)).toEqual(["B2.4"]);
});

describe("where to read a rule of an earlier issue", () => {
  const log = [issue(2026, 1, "a"), issue(2026, 2, "b"), issue(2026, 3, "c"), issue(2027, 1, "c")];
  const changes: Record<string, Changed[]> = {
    // the first rule goes, the next takes its number, and keeps it when it is reworded
    "2026-sporting-02": [change("removed", "B5.2.1"), change("moved", "B5.2.1", "B5.2.3")],
    "2026-sporting-03": [change("amended", "B5.2.1")],
    "2027-sporting-01": [change("removed", "B5.2.1")],
  };
  const from = (at: number) => whereabouts(log[at], log, async (i) => changes[i.slug] ?? []);

  it("follows it to the number it has now", async () => {
    const now = await from(0);
    expect(now("sporting:B5.2.3")).toBe("/regulations/sporting/B5.2.1");
    expect(now("sporting:B5.2.1")).toBeNull(); // gone: what has its number today is another rule
  });
  it("looks only at the same season's rulebook", async () => {
    expect((await from(2))("sporting:B5.2.1")).toBe("/regulations/sporting/B5.2.1");
  });
  it("opens the season's own text if it has one", () => {
    expect(pageOf("sporting:B5.2.2", 2026)).toMatch(/B5\.2\.2$/);
    expect(pageOf("sporting:Z9", 2026)).toBeNull();
  });
});
