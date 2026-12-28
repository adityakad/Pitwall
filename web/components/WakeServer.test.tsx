import { render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { WakeServer } from "./WakeServer";

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

it.each([
  ["/regulations", 1],
  ["/evals", 1],
  ["/", 0], // the chat there asks by itself
])("opening %s wakes the server %i times", (path, times) => {
  const fetched = vi.fn(async () => new Response("{}"));
  vi.stubGlobal("fetch", fetched);
  window.history.pushState({}, "", path);
  const { rerender } = render(<WakeServer />);
  rerender(<WakeServer />); // moving on to another page
  expect(fetched).toHaveBeenCalledTimes(times);
});

it("a server that can't be reached doesn't disturb the page", () => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new Error("offline"))));
  window.history.pushState({}, "", "/evals");
  expect(() => render(<WakeServer />)).not.toThrow();
});
