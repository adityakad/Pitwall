// Which season it is, and what that makes of a rule: in force, over, or still to come.

/** The season whose rules are in force. Change it with "season" in data/sources.json and EDITION
 * in lib/regulations.ts: a test compares them. */
export const SEASON: number = 2027;
/** The newest season with rulebooks of its own. */
export const NEWEST = 2027;

export type When = "past" | "now" | "later";

export function when(from: number | null | undefined, until?: number | null, now = SEASON): When {
  if (until && until < now) return "past";
  return from && from > now ? "later" : "now";
}

/** "From 2027", or "2027 only" when another change ends it. */
export function seasonLabel(from: number, until?: number | null): string {
  if (!until) return `From ${from}`;
  return until === from ? `${from} only` : `${from} to ${until}`;
}

/** A season's year on a rule that isn't in force: "From 2028", "2026 only". */
export const yearLabel = (year: number, now = SEASON) => seasonLabel(year, year < now ? year : null);

/** What the page of changes is called. */
export const changesTitle = (now = SEASON) =>
  now < NEWEST ? `What changes in ${NEWEST} and after` : `What changed in ${NEWEST}, and what comes after`;
