// The daily question's calendar. Days are written "2026-12-24" and change at midnight UTC, the
// same moment for everyone, so that people can compare.

const DAY = 86_400_000;

export const today = (now = Date.now()): string => new Date(now).toISOString().slice(0, 10);

const start = (day: string) => Date.parse(`${day}T00:00:00Z`);

export const addDays = (day: string, days: number): string => today(start(day) + days * DAY);

export const daysBetween = (from: string, to: string): number => Math.round((start(to) - start(from)) / DAY);

/** A day with a question: from the first one up to today, whoever writes the address. */
export function isOpen(day: string, first: string, now: string): boolean {
  if (!/^\d{4}-\d\d-\d\d$/.test(day) || Number.isNaN(start(day))) return false;
  return today(start(day)) === day && day >= first && day <= now;
}

/** The week that ends today, without the days before the first question. */
export const lastWeek = (first: string, now: string): string[] =>
  [6, 5, 4, 3, 2, 1, 0].map((ago) => addDays(now, -ago)).filter((day) => day >= first);

const written = (options: Intl.DateTimeFormatOptions) => (day: string) =>
  new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" }).format(start(day));

export const longDay = written({ weekday: "long", day: "numeric", month: "long" }); // Thursday 24 December
export const weekday = written({ weekday: "short" });

/** How long until the next question: "7 h 12 min". */
export function untilNext(now = Date.now()): string {
  const minutes = Math.ceil((DAY - (now % DAY)) / 60_000);
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
}

// --- What this visitor answered, kept in the browser only ----------------------------------------

export interface Played {
  pick: number; // which of the three choices
  right: boolean;
}

export type Results = Record<string, Played>;

const KEY = "pitwall:daily:v1";

export function loadResults(): Results {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (!saved || typeof saved !== "object") return {};
    return Object.fromEntries(
      Object.entries(saved).filter(([, played]) => Number.isInteger(played?.pick) && typeof played?.right === "boolean"),
    );
  } catch {
    return {}; // no storage, or something else wrote there
  }
}

/** Adds a day's answer. The first one counts: a day can't be played twice. */
export function saveResult(day: string, played: Played): Results {
  const results = { [day]: played, ...loadResults() };
  try {
    localStorage.setItem(KEY, JSON.stringify(results));
  } catch {
    // private browsing: it counts until the page is left
  }
  return results;
}

/** "Right 5 of 6", over every day played. */
export function tally(results: Results): { right: number; of: number } {
  const played = Object.values(results);
  return { right: played.filter((p) => p.right).length, of: played.length };
}

/** A quote for people: table rows as a line of text, and dots where it begins inside a sentence. */
export const readable = (quote: string): string =>
  quote.startsWith("|")
    ? quote
        .split(/\|\s*\|/)
        .map((row) => row.split("|").map((cell) => cell.trim()).filter(Boolean).join(": "))
        .join(", ")
    : /^[a-z]/.test(quote)
      ? `… ${quote}`
      : quote;
