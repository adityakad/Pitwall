import { afterEach, describe, expect, it, vi } from "vitest";
import { callTool, curl, toolCall, wave } from "./mcp";

const answering = (body: unknown, status = 200) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));

afterEach(() => vi.unstubAllGlobals());

describe("a tool call", () => {
  it("says the same in the headers and in the body, as the protocol wants", () => {
    const { headers, body } = toolCall("read_rule", { article: "B8.2.2" });
    expect(headers["Mcp-Method"]).toBe(body.method);
    expect(headers["Mcp-Name"]).toBe(body.params.name);
    expect(body.params._meta["io.modelcontextprotocol/protocolVersion"]).toBe(headers["MCP-Protocol-Version"]);
    expect(body.params.arguments).toEqual({ article: "B8.2.2" });
  });

  it("gives the tool's text", async () => {
    answering({ result: { content: [{ type: "text", text: "# Art. B8.2.2" }], isError: false } });
    expect(await callTool("read_rule", { article: "B8.2.2" })).toMatchObject({ text: "# Art. B8.2.2", mistaken: false });
  });

  it("tells a mistake in the call from a server that failed", async () => {
    const text = "Error executing tool read_rule: There is no 'B99' in the rules.";
    answering({ result: { content: [{ type: "text", text }], isError: true } });
    expect(await callTool("read_rule", { article: "B99" })).toMatchObject({ text: "There is no 'B99' in the rules.", mistaken: true });
    answering({ error: { code: -32603, message: "Internal error" } }, 500);
    await expect(callTool("read_rule", { article: "B99" })).rejects.toThrow("Internal error");
    answering({ detail: "Not Found" }, 404);
    await expect(callTool("read_rule", { article: "B99" })).rejects.toThrow("The server answered 404.");
  });

  it("can be pasted into a terminal, also with an apostrophe in it", () => {
    const command = curl("search_rules", { query: "a driver's engines" }, "https://x.example/mcp");
    expect(command).toContain("curl https://x.example/mcp");
    expect(command).toContain(`"query":"a driver'\\''s engines"`);
  });
});

describe("the wave", () => {
  it("has a bar per word, as tall as the word is long", () => {
    const bars = wave(["a", "Championship", "unconstitutionally"], 10);
    expect(bars.map((b) => b.height)).toEqual([1 / 12, 1, 1]);
    expect(bars.map((b) => [b.from, b.to])).toEqual([[0, 1], [1, 2], [2, 3]]);
  });

  it("shares a long text's words among its bars, leaving none out", () => {
    const bars = wave(Array.from({ length: 1000 }, () => "word"), 150);
    expect(bars).toHaveLength(150);
    expect(bars[0].from).toBe(0);
    expect(bars.at(-1)!.to).toBe(1000);
    expect(bars.every((b, i) => i === 0 || b.from === bars[i - 1].to)).toBe(true);
    expect(wave([], 150)).toEqual([]);
    expect(wave(["Formula", "a", "of", "an"], 2).map((b) => b.height)).toEqual([7 / 12, 2 / 12]);
  });
});
