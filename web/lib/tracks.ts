// For every rule of today, the days it was written or reworded: read on the server from the log.

import { type Day, storyOf } from "./log";
import { type Track, idNow, rulesNow } from "./replay";
import type { RawRulebook } from "./rulebook";

export function tracksOf(section: RawRulebook["sections"][number], days: Day[]): Track[] {
  const dayOf = new Map(days.flatMap(({ issues }, day) => issues.map((i) => [i.slug, day] as const)));
  const first = days.findIndex((d) => d.issues.some((i) => i.document === section.key));
  return rulesNow(section).map((rule) => {
    const story = storyOf(idNow(rule)).filter(({ kind }) => kind !== "moved");
    const on = [...new Set(story.map(({ issue }) => dayOf.get(issue.slug)!))].sort((a, b) => a - b);
    const written = story.find(({ kind }) => kind === "new");
    return { from: written ? dayOf.get(written.issue.slug)! : first, on };
  });
}

