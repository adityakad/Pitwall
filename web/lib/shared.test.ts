import { afterEach, expect, it, vi } from "vitest";
import { asResponse, openShared, openSoon } from "./shared";

afterEach(() => vi.unstubAllGlobals());

it("opens a prepared answer without the API, with how it was found", async () => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("asleep"))));
  const shared = (await openShared("race-distance-2027"))!;
  const response = asResponse(shared);
  expect(response.read!.length).toBeGreaterThan(0);
  expect(response.usage?.input_tokens).toBeGreaterThan(0);
  expect(response).not.toHaveProperty("how");
});

it("doesn't let a link preview wait for a sleeping API, or fail with it", async () => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
  expect(await openSoon("text.signature", 20)).toBeNull();
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("down"))));
  expect(await openSoon("text.signature")).toBeNull();
  await expect(openShared("text.signature")).rejects.toThrow("down"); // the page itself says so
});
