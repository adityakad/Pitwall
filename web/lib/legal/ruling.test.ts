import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import verdicts from "@/data/verdicts.json";
import { ruling } from "@/test/legal";
import { jsonResponse } from "@/test/fixtures";
import { COLS, LINE, letters } from "./matrix";
import {
  EXAMPLES, IDLE, INVESTIGATED, MAX_CHARS, NOTED, NO_SIGNAL, PENALTIES, asResponse, boardOf, dictated, inOrder, keep, keptRulings, openRuling, spokenRuling,
  withFact,
} from "./ruling";
import type { PenaltyKind } from "./types";

const words = (board: { lines: { text: string }[] }) => board.lines.map((l) => l.text);

describe("what stands on the panel", () => {
  it("says the verdict in the colour of a flag", () => {
    expect(boardOf(ruling({ outcome: "allowed" }))).toEqual({ flag: "green", lines: [{ text: "Legal", size: 3 }] });
    expect(boardOf(ruling({ outcome: "depends" })).flag).toBe("yellow");
    expect(words(boardOf(ruling({ outcome: "not_covered" })))).toEqual(["Not in", "these rules"]);
  });

  it("adds what it costs, or who decides", () => {
    const [penalty] = ruling().penalties;
    const costing = (...kinds: PenaltyKind[]) => words(boardOf(ruling({ penalties: [{ ...penalty, kinds }] })))[1];
    expect(costing("stop_and_go", "drive_through")).toBe("Drive-through · Stop-and-go");
    expect(costing("stop_and_go", "ten_seconds", "five_seconds", "drive_through")).toBe("5 seconds or more");
    expect(words(boardOf(ruling({ penalties: [] })))).toEqual(["Not legal", "The stewards decide"]);
    expect(words(boardOf(ruling({ penalties: [], general: [], discretion: null })))).toEqual(["Not legal"]);
  });

  it("fits, whatever the penalty", () => {
    const [penalty] = ruling().penalties;
    const boards = [IDLE, NOTED, INVESTIGATED, NO_SIGNAL, boardOf(ruling({ penalties: [], general: [] }))];
    for (const outcome of ["allowed", "depends", "not_covered"] as const) boards.push(boardOf(ruling({ outcome })));
    for (const kind of Object.keys(PENALTIES) as PenaltyKind[]) {
      boards.push(boardOf(ruling({ penalties: [{ ...penalty, kinds: [kind] }] })));
      boards.push(boardOf(ruling({ penalties: [{ ...penalty, kinds: [kind, "suspension", "disqualification"] }] })));
    }
    for (const { text, size } of boards.flatMap((b) => b.lines)) expect(letters(text, size).width, text).toBeLessThanOrEqual(COLS);
  });

  it("writes along with who is typing", () => {
    const { lines, align } = dictated("In qualifying a driver on a slow lap stays on the racing line");
    expect(align).toBe("left");
    expect(lines.map((l) => l.text)).toEqual(["IN QUALIFYING A DRIVER ON", "A SLOW LAP STAYS ON THE", "RACING LINE_"]);
    for (const { text } of dictated("x".repeat(80)).lines) expect(text.length).toBeLessThanOrEqual(LINE);
  });
});

describe("a ruling", () => {
  it("lists each penalty once, from the lightest", () => {
    expect(inOrder(["disqualification", "five_seconds", "reprimand", "five_seconds"])).toEqual(["reprimand", "five_seconds", "disqualification"]);
  });

  it("takes one more fact, unless the description gets too long", () => {
    expect(withFact("A car is let go too early", "It was in the race.")).toBe("A car is let go too early. It was in the race.");
    expect(withFact("Was it early?", "It was in the race.")).toBe("Was it early? It was in the race.");
    expect(withFact("x".repeat(MAX_CHARS - 5), "It was in the race.")).toBeNull();
  });

  it("is read out as its verdict and the reason", () => {
    expect(spokenRuling(ruling())).toBe("Not legal. A team may only let a car go when that endangers nobody (Art. B1.6.3).");
  });

  it("tells how it was found like an answer does", () => {
    const response = asResponse(ruling());
    expect(response.citations).toHaveLength(2);
    expect(response.cited_article_ids).toEqual(["B1.6.3"]);
    expect(asResponse(ruling({ timings_ms: { retrieval: 80, wording: 700, generation: 2000 } })).timings_ms.retrieval).toBe(780);
    expect(asResponse(ruling({ outcome: "not_covered", rules: [], penalties: [] })).refusal_reason).toBe("not_supported");
  });
});

describe("a link to a ruling", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("opens an example that ships with the site", async () => {
    const shared = await openRuling("jump-start");
    expect(shared?.verdict).toMatchObject({ outcome: "against", share: "jump-start", incident: EXAMPLES[0].incident });
    expect(await openRuling("nothing-like-it")).toBeNull();
  });

  it("asks the API about a signed one, which knows whether it was changed", async () => {
    const answers: Record<string, Response> = {
      "a.b": jsonResponse({ verdict: ruling({ share: null }), judged_on: "2026-12-29", outdated: false }, 200),
      "a.c": jsonResponse({ detail: "no" }, 404),
      "a.d": jsonResponse({ detail: "oh" }, 503),
    };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => answers[url.split("/").pop()!]));
    expect((await openRuling("a.b"))?.verdict.share).toBe("a.b");
    expect(await openRuling("a.c")).toBeNull();
    await expect(openRuling("a.d")).rejects.toThrow("503");
  });
});

it("every example has its verdict, with what it should be", () => {
  const saved = verdicts as unknown as { slug: string; verdict: { incident: string; outcome: string; prepared_on: string } }[];
  expect(saved.map((v) => [v.slug, v.verdict.incident, v.verdict.outcome])).toEqual(EXAMPLES.map((e) => [e.slug, e.incident, e.outcome]));
});

describe("the last ones in this tab", () => {
  beforeEach(() => sessionStorage.clear());

  it("keeps ten, the newest first, and a rating with its ruling", () => {
    for (let i = 0; i < 12; i++) keep({ id: `${i}`, ruling: ruling() });
    expect(keptRulings().map((k) => k.id)).toEqual(["11", "10", "9", "8", "7", "6", "5", "4", "3", "2"]);
    keep({ id: "5", ruling: ruling(), rating: "wrong" });
    expect(keptRulings()).toHaveLength(10);
    expect(keptRulings()[0]).toMatchObject({ id: "5", rating: "wrong" });
  });

  it("starts empty when the storage is broken", () => {
    sessionStorage.setItem("pitwall:rulings:v1", "{oops");
    expect(keptRulings()).toEqual([]);
  });
});
