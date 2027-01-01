import { afterEach, expect, it, vi } from "vitest";
import { lastCheck, momentOf } from "./checks";

const answer = (response: () => Promise<Partial<Response>>) => vi.stubGlobal("fetch", vi.fn(response));
afterEach(() => vi.unstubAllGlobals());

it("says when the FIA's page was last looked at", async () => {
  answer(async () => ({ ok: true, json: async () => ({ workflow_runs: [{ run_started_at: "2026-12-31T18:04:59Z" }] }) }));
  expect(momentOf((await lastCheck())!)).toBe("31 December 2026 at 18:04 UTC");
});

it("says nothing if GitHub doesn't tell", async () => {
  answer(async () => ({ ok: false, status: 403 }));
  expect(await lastCheck()).toBeNull();
  answer(async () => ({ ok: true, json: async () => ({ workflow_runs: [] }) }));
  expect(await lastCheck()).toBeNull();
  answer(async () => Promise.reject(new Error("offline")));
  expect(await lastCheck()).toBeNull();
});
