import { describe, expect, it } from "vitest";
import { answer } from "@/test/fixtures";
import {
  type Conversation,
  type Message,
  MAX_CONVERSATIONS,
  STORAGE_KEY,
  historyFor,
  load,
  save,
  titleFrom,
} from "./conversations";

class MemoryStorage {
  data = new Map<string, string>();
  getItem(k: string) { return this.data.get(k) ?? null; }
  setItem(k: string, v: string) { this.data.set(k, v); }
}
const storage = () => new MemoryStorage() as unknown as Storage;

const conversation = (id: string, updatedAt: number, messages: Message[] = [
  { id: "u", role: "user", content: "q" },
]): Conversation => ({ id, title: id, createdAt: 0, updatedAt, messages });

describe("historyFor", () => {
  it("pairs questions with their answers and skips failed turns", () => {
    const messages: Message[] = [
      { id: "1", role: "user", content: "first" },
      { id: "2", role: "assistant", response: answer({ answer: "first answer" }) },
      { id: "3", role: "user", content: "failed" },
      { id: "4", role: "assistant", error: { status: 502, detail: "x" } },
      { id: "5", role: "user", content: "second" },
      { id: "6", role: "assistant", response: answer({ answer: "second answer" }) },
    ];
    expect(historyFor(messages)).toEqual([
      { role: "user", content: "first" },
      { role: "assistant", content: "first answer" },
      { role: "user", content: "second" },
      { role: "assistant", content: "second answer" },
    ]);
    expect(historyFor(messages, 2)).toEqual([
      { role: "user", content: "second" },
      { role: "assistant", content: "second answer" },
    ]);
  });
});

describe("storage", () => {
  it("round-trips, newest first, and drops empty conversations", () => {
    const s = storage();
    save([conversation("old", 1), conversation("empty", 3, []), conversation("new", 2)], s);
    expect(load(s).map((c) => c.id)).toEqual(["new", "old"]);
  });

  it(`keeps at most ${MAX_CONVERSATIONS}`, () => {
    const s = storage();
    save(Array.from({ length: 40 }, (_, i) => conversation(`c${i}`, i)), s);
    const kept = load(s);
    expect(kept).toHaveLength(MAX_CONVERSATIONS);
    expect(kept[0].id).toBe("c39");
  });

  it("survives corrupt or missing storage", () => {
    const s = storage();
    s.setItem(STORAGE_KEY, "{not json");
    expect(load(s)).toEqual([]);
    s.setItem(STORAGE_KEY, JSON.stringify([{ nope: true }, conversation("ok", 1)]));
    expect(load(s).map((c) => c.id)).toEqual(["ok"]);
    expect(load(undefined)).toEqual([]);
  });
});

it("titles are short and single-line", () => {
  expect(titleFrom("  How many\n drivers?  ")).toBe("How many drivers?");
  expect(titleFrom("x".repeat(100))).toHaveLength(58);
});
