// Everything the command palette can jump to, and how what is typed finds it.

import { type Atlas, chapterName, labelFor } from "./atlas";
import { entryHref } from "./regulations";
import { PARTS } from "./scene/parts";
import { changesTitle } from "./season";
import { SECTIONS, sectionShort } from "./sections";

export interface Destination {
  kind: "page" | "part" | "chapter" | "article" | "definition";
  label: string;
  id?: string; // article number, matched from its start
  detail: string;
  year?: number; // of a text that is not in force
  href: string;
  siblings?: string; // clauses of one section that all carry its title
}

const PAGES: Destination[] = [
  { kind: "page", label: changesTitle(), detail: "Every rule that changes, word by word", href: "/regulations/changes" },
  { kind: "page", label: "The rulebook log", detail: "Every issue from the FIA, and what it changed", href: "/regulations/log" },
  { kind: "page", label: "Was that legal?", detail: "Say what happened, see the rule and the penalty", href: "/was-that-legal" },
  { kind: "page", label: "The car in numbers", detail: "Its sizes, and the boxes it has to fit in", href: "/car" },
  { kind: "page", label: "The question of the day", detail: "One a day, and the article that settles it", href: "/daily" },
  { kind: "page", label: "Forty minutes to lights out", detail: "The start of a race, and your reaction time", href: "/start" },
  { kind: "page", label: "How often answers are right", detail: "Evals", href: "/evals" },
  { kind: "page", label: "Use PitWall in Claude, ChatGPT or your editor", detail: "The rules for other assistants, through MCP", href: "/connect" },
  { kind: "page", label: "Ask a question", detail: "Answers with quotes", href: "/" },
  { kind: "page", label: "The whole rulebook", detail: "All six sections at a glance", href: "/regulations" },
];
const CONTENTS = SECTIONS.map(({ key, letter, name }): Destination => ({
  kind: "page",
  label: name,
  detail: `Section ${letter}, contents`,
  href: `/regulations/${key}`,
}));

export function destinations(atlas: Atlas | null): Destination[] {
  const parts = PARTS.map(({ key, label }): Destination => ({
    kind: "part",
    label,
    detail: "Part of the car",
    href: `/?part=${key}`,
  }));
  if (!atlas) return [...PAGES, ...parts, ...CONTENTS];
  const chapters = atlas.chapters.flatMap(({ document, heading }, i): Destination[] => {
    const first = atlas.entries.find((e) => e.chapter === i);
    // the chapter that lists later years' versions has a page of its own
    if (!first || /approved changes/i.test(heading)) return [];
    const number = heading.split(":")[0].replace(/^article\s+/i, "");
    return [{
      kind: "chapter",
      label: chapterName(heading),
      id: number.replace(/^APPENDIX/, "Appendix"),
      detail: `${sectionShort(document)} chapter`,
      href: entryHref(first.id),
    }];
  });
  const entries = atlas.entries.map((entry): Destination => {
    const { name, year, title } = labelFor(entry);
    const document = sectionShort(entry.id.split(":")[0]);
    if (entry.id.split(":").length > 2) {
      return { kind: "definition", label: name, detail: `Defined term, ${document}`, year, href: entryHref(entry.id) };
    }
    const siblings = title && `${entry.id.replace(/\.\d+(?=@|$)/, "")} ${title}`;
    return { kind: "article", id: name, label: title || name, detail: document, year, href: entryHref(entry.id), siblings };
  });
  return [...PAGES, ...parts, ...CONTENTS, ...chapters, ...entries];
}

const BONUS = { page: 6, part: 5, chapter: 4, definition: 3, article: 0 };
// "ferme" finds "Fermé"
const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const words = (text: string) => plain(text).split(/[^a-z0-9.]+/).filter(Boolean);

/** How well a destination answers the query; 0 when it doesn't. */
export function score(d: Destination, query: string): number {
  const q = plain(query);
  const id = d.id?.toLowerCase();
  const late = d.year ? 2 : 0; // today's rule before another year's
  if (id === q) return 200 - late;
  // "b5.2", or "5.2" without the letter: first what is inside B5.2, then B5.20 and on. Without the
  // letter, the race and the car come before the money.
  const at = id?.startsWith(q) ? 0 : /^\d/.test(q) && id?.slice(1).startsWith(q) ? 1 : -1;
  const aside = at === 1 && !/^[bc]/.test(id!) ? 10 : 0;
  if (id && at !== -1) return (/^(\.|$)/.test(id.slice(at + q.length)) ? 170 : 150) - id.length - at - aside - late;
  // A dot asks for a number and nothing else.
  if (/^[a-f]?\d+\./.test(q)) return 0;
  const label = plain(d.label);
  const own = [...words(d.label), ...(id ? words(id) : []), ...words(d.detail)];
  if (!words(q).length || !words(q).every((w) => own.some((o) => o.startsWith(w)))) return 0;
  const start = label === q ? 30 : label.startsWith(q) ? 15 : words(q).every((w) => words(label).some((o) => o.startsWith(w))) ? 8 : 0;
  return 50 + start + BONUS[d.kind] - Math.min(10, label.length / 10) - late;
}

/** The best matches, best first; without a query, the pages and the parts of the car. Clauses that
 * share their section's title are listed once, by the first, unless a number was asked for. */
export function find(all: Destination[], query: string, limit = query.trim() ? 8 : 11): Destination[] {
  const q = query.trim().replace(/\s+/g, " ").replace(/^art(?:icle|\.)?\s*(?=[a-f]?\d)/i, "");
  if (!q) return all.filter((d) => d.kind === "page" || d.kind === "part").slice(0, limit);
  const seen = new Map<string, number>();
  const first = (key: string) => seen.set(key, (seen.get(key) ?? 0) + 1).get(key) === 1;
  const byNumber = /^(appendix )?[a-f]?\d/i.test(q);
  return all
    .map((d, i) => ({ d, i, s: score(d, q) }))
    .filter(({ s }) => s > 0)
    .sort((a, b) => b.s - a.s || a.i - b.i)
    .filter(({ d }) => first(d.href) && (byNumber || !d.siblings || first(d.siblings)))
    .slice(0, limit)
    .map(({ d }) => {
      const clauses = byNumber || !d.siblings ? 1 : seen.get(d.siblings)!;
      return clauses > 1 ? { ...d, detail: `${d.detail}, first of ${clauses}` } : d;
    });
}
