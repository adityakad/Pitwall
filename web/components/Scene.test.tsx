import { readFileSync } from "node:fs";
import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Scene, { type SceneProps } from "./Scene";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("steps aside when the browser can't draw it", async () => {
  vi.stubGlobal("fetch", async () => new Response(readFileSync("public/atlas.json", "utf8")));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const onUnavailable = vi.fn();
  const props: SceneProps = {
    mode: "car",
    searching: false,
    settled: false,
    found: [],
    cited: [],
    hovered: null,
    throttle: 0,
    onHover: vi.fn(),
    onAsk: vi.fn(),
    onUnavailable,
  };
  render(<Scene {...props} />);
  await waitFor(() => expect(onUnavailable).toHaveBeenCalledOnce());
});
