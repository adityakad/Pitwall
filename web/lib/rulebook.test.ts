import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { type RawRule, type RawRulebook, chapterHref, countStates, noteFor } from "./rulebook";
import { SECTIONS } from "./sections";

const { sections } = JSON.parse(readFileSync("public/rulebook.json", "utf8")) as RawRulebook;
const chapter = (document: string, id: string) => sections.find((s) => s.key === document)!.chapters.find((c) => c.id === id)!;

describe("the whole rulebook", () => {
  it("has the six sections the app knows, in order", () => {
    expect(sections.map(({ key, letter }) => [key, letter])).toEqual(SECTIONS.map(({ key, letter }) => [key, letter]));
  });

  it("counts what becomes of every rule once", () => {
    const all = sections.flatMap((s) => s.chapters);
    const total = all.reduce((n, c) => n + c.rules.length, 0);
    const counts = countStates(all);
    expect(counts.same + counts.amended + counts.new + counts.removed).toBe(total);
    expect(counts.removed).toBe(all.flatMap((c) => c.rules).filter(([, , fate]) => fate === "removed").length);
    expect(countStates([{ id: "B1", heading: "", rules: [["a:1", "One", "moved", "a:2@2027"]] }]).same).toBe(1);
  });

  it("opens the chapter on the contents page", () => {
    expect(chapterHref("technical", chapter("technical", "C3"), [2026, 2027], 2026)).toBe("/regulations/technical?chapter=c3#c3");
    expect(chapterHref("technical", chapter("technical", "Appendix C1"), [2026, 2027], 2026)).toMatch(/\?chapter=appendix-c1#appendix-c1$/);
  });

  it("opens a chapter that only exists next season in that season, and a short appendix itself", () => {
    const later: RawRule[] = [["", "One", "new", "operational:F6.1@2027"], ["", "Two", "new", "operational:F6.2@2027"]];
    expect(chapterHref("operational", { id: "F6", heading: "", rules: later }, [2026, 2027], 2026)).toBe(
      "/regulations/operational?season=2027&chapter=f6#f6",
    );
    expect(chapterHref("sporting", { id: "Appendix B4", heading: "", rules: [["sporting:Appendix B4", "PODIUM"]] }, [2026, 2027], 2026)).toBe(
      "/regulations/sporting/Appendix%20B4",
    );
  });

  it("says what a rule is and what becomes of it", () => {
    expect(noteFor(["sporting:B1.1.1", "Points"], 2027, 2026)).toMatchObject({ number: "B1.1.1", name: "Points", note: null });
    expect(noteFor(["technical:C1.2", "A", "amended", "technical:C1.3@2027"], 2027, 2026).note).toBe("Reworded in 2027, as C1.3");
    expect(noteFor(["technical:C1.2", "A", "amended", "technical:C1.2@2027"], 2027, 2026).note).toBe("Reworded in 2027");
    expect(noteFor(["technical:C1.2", "A", "moved", "technical:C1.4@2027"], 2027, 2026).note).toBe("Same words in 2027, as C1.4");
    expect(noteFor(["technical:C1.2", "A", "removed"], 2027, 2026).note).toBe("Gone in 2027");
    const added = noteFor(["", "A", "new", "technical:C1.9@2027"], 2027, 2026);
    expect(added).toMatchObject({ number: "C1.9", note: "New in 2027", href: "/regulations/technical/C1.9@2027" });
    expect(noteFor(["sporting:Appendix B1:Pit Lane", "Pit Lane"], 2027, 2026).number).toBe("Definition");
  });

  it("leads to the rule in force once the next season has begun", () => {
    const note = (rule: RawRule) => noteFor(rule, 2027, 2027);
    const reworded = note(["technical:C1.2", "A", "amended", "technical:C1.3@2027"]);
    expect(reworded).toMatchObject({ number: "C1.3", note: "Reworded in 2027, was C1.2", href: "/regulations/technical/C1.3@2027" });
    expect(note(["technical:C1.2", "A", "removed"])).toMatchObject({ number: "C1.2", note: "Gone in 2027", href: "/regulations/technical/C1.2" });
    expect(note(["technical:C1.2", "A"])).toMatchObject({ number: "C1.2", note: null });

    const open = (id: string, rules: RawRule[]) => chapterHref("operational", { id, heading: "", rules }, [2026, 2027], 2027);
    expect(open("F6", [["", "One", "new", "operational:F6.1@2027"], ["", "Two", "new", "operational:F6.2@2027"]])).toBe("/regulations/operational?chapter=f6#f6");
    expect(open("F7", [["operational:F7.1", "One", "removed"], ["operational:F7.2", "Two", "removed"]])).toBe("/regulations/operational?season=2026&chapter=f7#f7");
    expect(open("Appendix F2", [["operational:Appendix F2", "A", "amended", "operational:Appendix F2@2027"]])).toBe("/regulations/operational/Appendix%20F2@2027");
  });

  it("gives every rule a page to open", () => {
    const rules = sections.flatMap((s) => s.chapters.flatMap((c) => c.rules));
    expect(rules.filter(([now, name, , then]) => !(now || then) || !name.trim())).toEqual([]);
  });
});
