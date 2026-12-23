// The six sections of the F1 regulations. The keys are used in entry ids and links, as in the API
// (src/pitwall/ingest/sections.py).

export const SECTIONS = [
  {
    key: "general",
    letter: "A",
    short: "General",
    name: "General Provisions",
    about: "How a season works: points and titles, who may enter, and what happens when someone breaks a rule.",
  },
  {
    key: "sporting",
    letter: "B",
    short: "Sporting",
    name: "Sporting Regulations",
    about: "The race weekend, from first practice to the podium: sessions, flags, tyres and penalties.",
  },
  {
    key: "technical",
    letter: "C",
    short: "Technical",
    name: "Technical Regulations",
    about: "The car. What every part may weigh, measure and be made of.",
  },
  {
    key: "financial",
    letter: "D",
    short: "Team finances",
    name: "Financial Regulations for teams",
    about: "The cost cap: how much a team may spend, what counts, and what going over it costs.",
  },
  {
    key: "pu-financial",
    letter: "E",
    short: "Engine finances",
    name: "Financial Regulations for engine makers",
    about: "The same for the companies that build the power units, with a cap of their own.",
  },
  {
    key: "operational",
    letter: "F",
    short: "Operational",
    name: "Operational Regulations",
    about: "Back at the factory: summer shutdown, wind tunnel hours and engine test benches.",
  },
] as const;

export type SectionKey = (typeof SECTIONS)[number]["key"];

export const sectionOf = (key: string) => SECTIONS.find((s) => s.key === key);

/** "Sporting", for tight spaces. */
export const sectionShort = (key: string): string => sectionOf(key)?.short ?? key;

/** "Sporting Regulations" */
export const sectionName = (key: string): string => sectionOf(key)?.name ?? key;

/** "2027, 2028 and 2029" */
export const listed = (items: (string | number)[]): string =>
  items.length > 1 ? `${items.slice(0, -1).join(", ")} and ${items.at(-1)}` : String(items[0] ?? "");
