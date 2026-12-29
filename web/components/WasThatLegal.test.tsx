import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MAX_CHARS } from "@/lib/legal/ruling";
import type { Ruling } from "@/lib/legal/types";
import { jsonResponse, sseBody, streamResponse } from "@/test/fixtures";
import { ruling } from "@/test/legal";
import { WasThatLegal } from "./WasThatLegal";

// The panel needs a canvas: here, only what it is told to show.
let panel: { lines: string[]; flag: string; busy: boolean };
vi.mock("./LightPanel", () => ({
  LightPanel: ({ board, busy }: { board: { flag: string; lines: { text: string }[] }; busy: boolean }) => {
    panel = { lines: board.lines.map((l) => l.text), flag: board.flag, busy };
    return null;
  },
}));

function mockApi(judge: (incident: string) => Response | Promise<Response>) {
  const asked: string[] = [];
  const rated: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/health")) return jsonResponse({ status: "ok", records_questions: true }, 200);
      const body = JSON.parse(init!.body as string);
      if (url.endsWith("/feedback")) {
        rated.push(body);
        return jsonResponse({}, 200);
      }
      expect(url).toMatch(/\/verdicts\/stream$/);
      asked.push(body.incident);
      return judge(body.incident);
    }),
  );
  return { asked, rated };
}

const stream = (verdict: Ruling) =>
  streamResponse(
    sseBody([
      { event: "stage", data: { stage: "retrieving" } },
      { event: "sources", data: { passages: [{ entry_id: "sporting:B1.6.3", article_id: "B1.6.3", title: "Pit Lane Driving", document: "sporting", page: 11, applies_from: null }] } },
      { event: "stage", data: { stage: "generating" } },
      { event: "verdict", data: verdict },
    ]),
  );

const field = () => screen.getByLabelText("What happened?");
const describeIt = (text: string) => {
  fireEvent.change(field(), { target: { value: text } });
  fireEvent.keyDown(field(), { key: "Enter" });
};

beforeEach(() => {
  sessionStorage.clear();
  window.history.replaceState(null, "", "/was-that-legal");
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("writes along, investigates, then says whether it was legal and why", async () => {
  let answer!: (r: Response) => void;
  const { asked } = mockApi(() => new Promise((resolve) => (answer = resolve)));
  render(<WasThatLegal />);
  expect(panel.lines).toEqual(["Was that", "legal?"]);
  expect(screen.getByRole("button", { name: "Judge it" })).toHaveProperty("disabled", true);
  fireEvent.change(field(), { target: { value: "A car is let go" } });
  expect(panel.lines).toEqual(["A CAR IS LET GO_"]);

  describeIt("  A car is let go\n into the path of another one. ");
  expect(asked).toEqual(["A car is let go into the path of another one."]);
  expect(panel).toMatchObject({ lines: ["Noted"], busy: true });
  await waitFor(() => expect(panel).toMatchObject({ lines: ["Under", "investigation"], flag: "yellow", busy: true }), { timeout: 2000 });

  await act(async () => answer(stream(ruling())));
  expect(await screen.findByRole("heading", { name: "Not legal" })).toBeTruthy();
  expect(panel).toEqual({ lines: ["Not legal", "Drive-through · Stop-and-go"], flag: "red", busy: false });
  expect(screen.getAllByRole("status")[0].textContent).toMatch(/^Not legal\. A team may only/);
  expect(within(screen.getByRole("list", { name: "Rules that decide it" })).getByText(/Cars must not be released/)).toBeTruthy();
  expect(screen.getByText("Drive-through")).toBeTruthy();
  expect(screen.getByText("In the race or sprint.")).toBeTruthy();
  expect(screen.getByText(/wholly or predominantly to blame/)).toBeTruthy();
});

it("judges again with a fact that wasn't said", async () => {
  const { asked } = mockApi((incident) =>
    stream(
      ruling({
        incident,
        ...(/qualifying/.test(incident) && {
          open: [],
          penalties: [],
          general: [{ session: "practice_or_qualifying", penalties: [{ kind: "lap_deleted", text: "may delete a lap time" }], citation: ruling().rules[0] }],
        }),
      }),
    ),
  );
  render(<WasThatLegal />);
  describeIt("A car is let go into the path of another one.");
  fireEvent.click(await screen.findByRole("button", { name: "It was in qualifying." }));
  expect(await screen.findByText("Lap time deleted")).toBeTruthy();
  expect(asked[1]).toBe("A car is let go into the path of another one. It was in qualifying.");
  expect(screen.getByText(/names no penalty of its own/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "It was in qualifying." })).toBeNull();
});

it("hands back a description that would get too long", async () => {
  const long = `${"x".repeat(MAX_CHARS - 10)}.`;
  mockApi((incident) => stream(ruling({ incident })));
  render(<WasThatLegal />);
  describeIt(long);
  fireEvent.click(await screen.findByRole("button", { name: "It was in the race." }));
  expect((field() as HTMLTextAreaElement).value).toHaveLength(MAX_CHARS);
});

it("keeps the ruling for when the visitor comes back from an article, with their rating", async () => {
  const { rated } = mockApi((incident) => stream(ruling({ incident })));
  const { unmount } = render(<WasThatLegal />);
  describeIt("A car is let go into the path of another one.");
  await screen.findByRole("heading", { name: "Not legal" });
  expect(window.location.search).toMatch(/^\?v=.+/);
  fireEvent.click(await screen.findByRole("button", { name: "No" }));
  await waitFor(() => expect(rated).toEqual([{ share: "abc.def", right: false, reason: null, note: "" }]));
  unmount();

  render(<WasThatLegal />);
  expect(await screen.findByRole("heading", { name: "Not legal" })).toBeTruthy();
  expect((await screen.findByRole("button", { name: "No" })).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Judge something else" }));
  expect((field() as HTMLTextAreaElement).value).toBe("");
  expect(window.location.search).toBe("");
});

it("says what went wrong, and keeps the text", async () => {
  mockApi(() => jsonResponse({ detail: "Too many requests. Try again in 60 seconds." }, 429));
  render(<WasThatLegal />);
  describeIt("A car is let go into the path of another one.");
  expect((await screen.findByRole("alert")).textContent).toContain("Try again in 60 seconds");
  expect(panel.lines).toEqual(["No signal"]);
  expect((field() as HTMLTextAreaElement).value).toBe("A car is let go into the path of another one.");
});

it("tells when the free server has to start first", async () => {
  vi.useFakeTimers();
  mockApi(() => new Promise(() => {}));
  render(<WasThatLegal />);
  describeIt("A car is let go into the path of another one.");
  expect(screen.queryByText(/Tyre warmers on/)).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(6100));
  expect(screen.getByText(/Tyre warmers on/)).toBeTruthy();
});

it("shows a ruling that a link brought, and says when some of it no longer stands", async () => {
  mockApi(() => stream(ruling()));
  render(<WasThatLegal opened={{ verdict: ruling({ outcome: "depends" }), judged_on: "2026-12-29", outdated: true }} />);
  expect(screen.getByRole("heading", { name: "It depends" })).toBeTruthy();
  expect(screen.getByText(/Judged by PitWall on/).textContent).toMatch(/29 December 2026, by the rules of 2026\. The regulations have been updated since/);
  expect(screen.getByText("What it would cost")).toBeTruthy();
  expect(screen.queryByText("Checked word for word")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Change the description" }));
  expect((field() as HTMLTextAreaElement).value).toBe("A car is let go into the path of another one.");
});
