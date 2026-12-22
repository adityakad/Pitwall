import { afterEach, describe, expect, it, vi } from "vitest";
import { answer, jsonResponse, sseBody, streamResponse } from "@/test/fixtures";
import { ApiError, SSEParser, streamAsk } from "./api";
import type { StreamEvent } from "./types";

afterEach(() => vi.unstubAllGlobals());

describe("SSEParser", () => {
  it("keeps partial events until their blank line arrives", () => {
    const parser = new SSEParser();
    expect(parser.push('event: stage\ndata: {"stage":"retr')).toEqual([]);
    expect(parser.push('ieving"}\n')).toEqual([]);
    expect(parser.push("\nevent: stage\r\ndata: {\"stage\":\"generating\"}\r\n\r\n")).toEqual([
      { event: "stage", data: { stage: "retrieving" } },
      { event: "stage", data: { stage: "generating" } },
    ]);
  });
});

describe("streamAsk", () => {
  const events: StreamEvent[] = [
    { event: "stage", data: { stage: "retrieving" } },
    {
      event: "sources",
      data: {
        passages: [
          { entry_id: "sporting:B5.2.2", article_id: "B5.2.2", title: null, document: "sporting", page: 35, applies_from: null },
        ],
      },
    },
    { event: "stage", data: { stage: "generating" } },
    { event: "answer", data: answer() },
  ];

  it("reports progress and resolves with the answer, sending the history", async () => {
    const fetchMock = vi.fn(async () => streamResponse(sseBody(events)));
    vi.stubGlobal("fetch", fetchMock);
    const seen: string[] = [];
    const history = [{ role: "user" as const, content: "earlier" }];
    const result = await streamAsk("and then?", history, (e) => seen.push(e.event));
    expect(seen).toEqual(["stage", "sources", "stage"]);
    expect(result.cited_article_ids).toEqual(["B5.2.2"]);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/ask\/stream$/);
    expect(JSON.parse(init.body as string)).toEqual({ question: "and then?", history });
  });

  it("turns an error event into an ApiError", async () => {
    const body = sseBody([{ event: "error", data: { status: 503, detail: "quota used up" } }]);
    vi.stubGlobal("fetch", vi.fn(async () => streamResponse(body)));
    await expect(streamAsk("q?", [], () => {})).rejects.toEqual(new ApiError(503, "quota used up"));
  });

  it("uses the API's message for HTTP errors such as rate limits", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ detail: "please wait a minute" }, 429)));
    await expect(streamAsk("q?", [], () => {})).rejects.toMatchObject({
      status: 429,
      message: "please wait a minute",
    });
  });

  it("explains a network failure and a stream that ends without an answer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(streamAsk("q?", [], () => {})).rejects.toMatchObject({ status: 0 });
    vi.stubGlobal("fetch", vi.fn(async () => streamResponse(sseBody(events.slice(0, 1)))));
    await expect(streamAsk("q?", [], () => {})).rejects.toThrow(/ended early/);
  });
});
