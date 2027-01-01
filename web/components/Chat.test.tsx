import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { STORAGE_KEY } from "@/lib/conversations";
import { RAIN_HAZARD, answer, jsonResponse, sseBody, streamResponse } from "@/test/fixtures";
import { Chat } from "./Chat";
import type { SceneProps } from "./Scene";

// The scene needs WebGL: here, only what the page tells it.
let scene: SceneProps;
vi.mock("./Scene", () => ({
  default: (props: SceneProps) => {
    scene = props;
    return null;
  },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(window.location.search),
}));

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response>;

function mockApi(ask: Handler) {
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/health")) return jsonResponse({ status: "ok" }, 200);
      calls.push({ url, body: init?.body ? JSON.parse(init.body as string) : null });
      return ask(url, init);
    }),
  );
  return calls;
}

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function ask(text: string) {
  fireEvent.change(screen.getByLabelText("Question"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

it("shows examples, then a cited answer with linked references", async () => {
  mockApi(() =>
    streamResponse(
      sseBody([
        { event: "stage", data: { stage: "retrieving" } },
        { event: "answer", data: answer() },
      ]),
    ),
  );
  render(<Chat />);
  expect(screen.getByText(/made of rules/)).toBeTruthy();
  await waitFor(() => expect(scene.mode).toBe("car"));
  expect(within(screen.getByRole("list", { name: "Examples" })).getAllByRole("button")).toHaveLength(7);
  ask("When does the pit lane open for the race?");

  const cited = await screen.findByRole("list", { name: "Cited articles" });
  expect(within(cited).getAllByRole("listitem")).toHaveLength(2);
  expect(within(cited).getByText("From 2027")).toBeTruthy();
  // both references in the answer link to their own card (current rule, 2027 change)
  const refs = screen.getAllByRole("link", { name: /^Art\. B5\.2\.2/ });
  expect(refs).toHaveLength(2);
  fireEvent.click(refs[1]);
  expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
  expect(document.querySelector(".meta")!.textContent).toContain("3.7 s · gemini-3.5-flash-lite");
  // each card links to its article in the regulations browser, with the quote to highlight
  const links = within(cited).getAllByRole("link", { name: "Read the full article" });
  expect(links[1].getAttribute("href")).toBe(
    `/regulations/sporting/B5.2.2@2027?quote=${encodeURIComponent(answer().citations[1].quote)}`,
  );
  // the map shows what was read, and what was cited; pointing at either end lights up the other
  expect(scene).toMatchObject({ mode: "map", settled: true, cited: ["sporting:B5.2.2", "sporting:B5.2.2@2027"] });
  expect(scene.found).toEqual(answer().read_entry_ids);
  act(() => scene.onHover("sporting:B5.2.2@2027"));
  expect(within(cited).getAllByRole("listitem")[1].className).toContain("hovered");
  // saved in this browser, listed in the history, and in the URL
  const [stored] = JSON.parse(localStorage.getItem(STORAGE_KEY)!);
  expect(window.location.search).toBe(`?c=${stored.id}`);
  fireEvent.click(screen.getByRole("button", { name: "History" }));
  expect(screen.getByRole("button", { name: "When does the pit lane open for the race?" })).toBeTruthy();
});

it("opens up how an answer was made, and lights what it read on the map", async () => {
  mockApi(() => streamResponse(sseBody([{ event: "answer", data: answer() }])));
  render(<Chat />);
  ask("When does the pit lane open for the race?");
  const how = (await screen.findByText("How this was answered")).closest("details")!;
  const steps = within(how).getAllByRole("listitem", { hidden: true }).map((li) => li.querySelector("h3")!.textContent);
  expect(steps).toEqual(["Rules searched40 ms", "Answer written3.7 s", "Quotes checkedunder 1 ms"]);
  expect(how.textContent).toContain("1,825 tokens in and 227 out. That would cost $0.0011 at list price");

  const rows = [...how.querySelectorAll("tbody tr")];
  const cells = (row: Element) => [...row.querySelectorAll("td")].map((td) => td.textContent);
  expect(rows.map(cells)).toEqual([["1st", "2nd", "1st"], ["–", "12th", "2nd"], ["same rule, other season"]]);
  expect(rows.map((r) => r.className)).toEqual(["cited", "", "cited"]);
  fireEvent.pointerEnter(rows[1]);
  expect(scene.hovered).toBe("sporting:B5.2.1");
});

it("says that it searched again, and what it read the second time", async () => {
  const [first, , other] = answer().read!;
  const beside = (article_id: string) => ({
    ...first, article_id, entry_id: `sporting:${article_id}`, title: null, ranks: {}, scores: {}, added: "section",
  });
  const data = answer({ second_look: ["opening of the pit exit", "start procedure"], read: [first, other, beside("B5.2.3"), beside("B5.2.4")] });
  mockApi(() => streamResponse(sseBody([{ event: "stage", data: { stage: "searching_again" } }, { event: "answer", data }])));
  render(<Chat />);
  ask("When can they leave the pits?");
  const how = (await screen.findByText("How this was answered")).closest("details")!;
  const steps = within(how).getAllByRole("listitem", { hidden: true }).map((li) => li.querySelector("h3")!.textContent);
  expect(steps.map((s) => s!.replace(/[\d.]+ m?s$|under.*/, ""))).toEqual(["Rules searched", "Searched again", "Answer written", "Quotes checked"]);
  expect(how.textContent).toContain("PitWall searched for “opening of the pit exit” and “start procedure”.");
  expect(how.textContent).toContain("read the first articles, then these");
  expect(how.querySelectorAll("tbody tr")).toHaveLength(2); // the neighbours only by their numbers
  expect(how.querySelector(".how-beside")!.textContent).toBe("Next to them: B5.2.3, B5.2.4");
});

it("answers a suggested question at once, with the API asleep", async () => {
  const calls = mockApi(() => Promise.reject(new Error("asleep")));
  const { container } = render(<Chat />);
  fireEvent.click(screen.getByRole("button", { name: /pit lane exit opened/ }));
  const cited = await screen.findByRole("list", { name: "Cited articles" });
  expect(within(cited).getAllByRole("listitem").length).toBeGreaterThan(0);
  expect(container.querySelector(".meta")!.textContent).toMatch(/prepared on \d+ \w+ 20\d\d · gemini/);
  expect(screen.getByRole("button", { name: "Share answer" })).toBeTruthy(); // /answer/pit-exit-before-race
  expect(scene.found!.length).toBeGreaterThan(0); // and the map lights up as for any answer
  expect(calls).toHaveLength(0);

  // a follow-up is a live question, with the prepared answer as its history
  ask("When is the pit lane exit opened before the race?");
  await screen.findByRole("alert");
  expect((calls[0].body as { history: unknown[] }).history).toHaveLength(2);
});

it("sends earlier turns with a follow-up and shows how it was read", async () => {
  const calls = mockApi((_, init) => {
    const body = JSON.parse(init!.body as string);
    const followUp = body.history.length > 0;
    return streamResponse(
      sseBody([
        {
          event: "answer",
          data: answer(
            followUp
              ? { question: body.question, standalone_question: "When is it opened from 2027?" }
              : {},
          ),
        },
      ]),
    );
  });
  render(<Chat />);
  ask("When is the pit lane exit opened?");
  await screen.findByRole("list", { name: "Cited articles" });
  ask("and from 2027?");
  await screen.findByText("When is it opened from 2027?");
  expect(calls).toHaveLength(2);
  expect(calls[1].body).toEqual({
    question: "and from 2027?",
    history: [
      { role: "user", content: "When is the pit lane exit opened?" },
      { role: "assistant", content: answer().answer },
    ],
  });
});

it("tells the scene about key presses and progress", async () => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  mockApi(async () => {
    await held;
    return streamResponse(sseBody([{ event: "answer", data: answer() }]));
  });
  render(<Chat />);
  await waitFor(() => expect(scene.throttle).toBe(0));
  ask("When is the pit lane exit opened?");
  expect(scene).toMatchObject({ throttle: 1, mode: "map", searching: true, settled: false });
  release();
  await screen.findByRole("list", { name: "Cited articles" });
  expect(scene).toMatchObject({ searching: false, settled: true });
  fireEvent.click(screen.getByRole("button", { name: "New question" }));
  expect(scene.mode).toBe("car");
  expect(window.location.search).toBe("");
});

it("says so when questions are kept", async () => {
  mockApi(() => streamResponse(""));
  const quiet = render(<Chat />);
  await waitFor(() => expect(fetch).toHaveBeenCalled());
  expect(screen.queryByText(/Questions are kept/)).toBeNull();
  quiet.unmount();
  vi.stubGlobal("fetch", vi.fn(async () => jsonResponse({ status: "ok", records_questions: true }, 200)));
  render(<Chat />);
  expect(await screen.findByText(/Questions are kept, without who asked them/)).toBeTruthy();
});

it("asks whether an answer was right only when that is kept", async () => {
  const sent: { url: string; body: unknown }[] = [];
  let keeps = false;
  let down = true;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/health")) return jsonResponse({ status: "ok", records_questions: keeps }, 200);
      if (url.endsWith("/feedback")) {
        sent.push({ url, body: JSON.parse(init!.body as string) });
        return down ? jsonResponse({ detail: "The rating couldn't be saved." }, 502) : new Response(null, { status: 204 });
      }
      return streamResponse(sseBody([{ event: "answer", data: answer({ share: "a.b" }) }]));
    }),
  );
  const without = render(<Chat />);
  ask("When is the pit lane exit opened?");
  await screen.findByRole("list", { name: "Cited articles" });
  expect(screen.queryByText("Was this right?")).toBeNull();
  without.unmount();

  keeps = true;
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  render(<Chat />);
  ask("When is the pit lane exit opened?");
  fireEvent.click(await screen.findByRole("button", { name: "Yes" }));
  expect(await screen.findByText("The rating couldn't be saved.")).toBeTruthy();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "No" }));
  expect(await screen.findByText("What was wrong?")).toBeTruthy();
  expect(sent.map((s) => s.body)).toEqual([
    { share: "a.b", right: true, reason: null, note: "" },
    { share: "a.b", right: false, reason: null, note: "" },
  ]);
  fireEvent.click(screen.getByRole("button", { name: "Yes" })); // a second thought
  expect(await screen.findByText("Thanks.")).toBeTruthy();
  expect(screen.queryByText("What was wrong?")).toBeNull();
});

it("says which question an answer was written for, and asks yours when told to", async () => {
  const known = "When does the pit lane exit open for the race?";
  const calls = mockApi((_, init) => {
    const { fresh } = JSON.parse(init!.body as string);
    return streamResponse(sseBody([{ event: "answer", data: { ...answer(), same_as: fresh ? null : known } }]));
  });
  render(<Chat />);
  ask("When does the pit exit open before the Grand Prix?");
  expect((await screen.findByText(known)).parentElement!.textContent).toContain("Already answered as");
  fireEvent.click(screen.getByRole("button", { name: "Answer mine instead" }));
  await waitFor(() => expect(screen.queryByText(known)).toBeNull());
  await screen.findByRole("list", { name: "Cited articles" });
  expect(calls.map((c) => (c.body as { fresh?: boolean }).fresh)).toEqual([undefined, true]);
});

it("asks about a part of the car", async () => {
  const calls = mockApi(() => streamResponse(sseBody([{ event: "answer", data: answer() }])));
  render(<Chat />);
  await waitFor(() => expect(scene).toBeTruthy());
  act(() => scene.onAsk("How thick must the plank be?"));
  await screen.findByRole("list", { name: "Cited articles" });
  expect(document.querySelector(".message.user")!.textContent).toBe("How thick must the plank be?");
  expect(calls).toHaveLength(0); // prepared, as every part's question is
});

it("has a headline that makes sense without the scene", async () => {
  mockApi(() => streamResponse(""));
  render(<Chat />);
  await waitFor(() => expect(scene).toBeTruthy());
  act(() => scene.onUnavailable());
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Ask the rulebook.");
});

it("shows a refusal as a refusal", async () => {
  mockApi(() =>
    streamResponse(
      sseBody([
        {
          event: "answer",
          data: answer({
            refused: true,
            refusal_reason: "not_supported",
            answer: "The regulations provided do not cover race results.",
            citations: [],
            cited_article_ids: [],
          }),
        },
      ]),
    ),
  );
  render(<Chat />);
  ask("Who won Monaco in 2023?");
  expect(await screen.findByText("The regulations found don't answer this")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Cited articles" })).toBeNull();
});

it("shows a deleted rule crossed out, and not as a citation", async () => {
  const gone = answer({ refused: true, refusal_reason: "deleted_rule", citations: [], cited_article_ids: [], deleted: RAIN_HAZARD, answer: "The FIA has deleted it." });
  mockApi(() => streamResponse(sseBody([{ event: "answer", data: gone }])));
  render(<Chat />);
  ask("What is a Rain Hazard?");
  const card = await screen.findByRole("region", { name: "Deleted rule: Rain Hazard" });
  expect([...card.querySelectorAll("del")].map((d) => d.textContent)).toEqual(["Art. B1.5.11", "Rain Hazard", RAIN_HAZARD.text]);
  expect(within(card).getByRole("link", { name: /See it crossed out/ }).getAttribute("href")).toBe("https://www.fia.com/sporting.pdf#page=8");
  expect(within(card).getByRole("link", { name: /as it is now/ }).getAttribute("href")).toBe("/regulations/sporting/B1.5.11");
  expect(within(card).queryByText("Checked word for word")).toBeNull();
  expect(screen.getByText("No longer a rule")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Cited articles" })).toBeNull();
});

it("offers retry after a failure, but not after a rate limit", async () => {
  let attempt = 0;
  mockApi(() => {
    attempt++;
    if (attempt === 1) return jsonResponse({ detail: "Answer generation failed" }, 502);
    if (attempt === 2) return streamResponse(sseBody([{ event: "answer", data: answer() }]));
    return jsonResponse({ detail: "please wait a minute" }, 429);
  });
  render(<Chat />);
  ask("When is the pit lane exit opened?");
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  await screen.findByRole("list", { name: "Cited articles" });
  ask("Another question?");
  await screen.findByText("please wait a minute");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("restores saved conversations and deletes them", async () => {
  mockApi(() => streamResponse(sseBody([{ event: "answer", data: answer() }])));
  const first = render(<Chat />);
  ask("When is the pit lane exit opened?");
  await screen.findByRole("list", { name: "Cited articles" });
  first.unmount();

  const open = window.location.search;
  const second = render(<Chat />);
  await screen.findByRole("list", { name: "Cited articles" }); // the URL reopens it
  expect(window.location.search).toBe(open);
  second.unmount();

  window.history.replaceState(null, "", "/");
  render(<Chat />);
  fireEvent.click(await screen.findByRole("button", { name: "History" }));
  const saved = await screen.findByRole("button", { name: "When is the pit lane exit opened?" });
  fireEvent.click(saved);
  await screen.findByRole("list", { name: "Cited articles" });
  fireEvent.click(screen.getByRole("button", { name: "History" }));
  fireEvent.click(screen.getByRole("button", { name: /Delete/ }));
  await waitFor(() => expect(JSON.parse(localStorage.getItem(STORAGE_KEY)!)).toEqual([]));
  expect(screen.getByText(/made of rules/)).toBeTruthy();
});

it("opens with a question ready to send from ?ask= and doesn't send it by itself", async () => {
  const calls = mockApi(() => streamResponse(sseBody([{ event: "answer", data: answer() }])));
  window.history.replaceState(null, "", "/?ask=Explain%20Art.%20B5.2.2");
  render(<Chat />);
  await waitFor(() =>
    expect((screen.getByLabelText("Question") as HTMLTextAreaElement).value).toBe("Explain Art. B5.2.2"),
  );
  expect(window.location.search).toBe("");
  expect(calls).toHaveLength(0);
});

it("points at the part of the car that a link asks for", async () => {
  mockApi(() => jsonResponse({}, 200));
  window.history.replaceState(null, "", "/?part=gearbox");
  render(<Chat />);
  await waitFor(() => expect(scene.show).toBe("gearbox"));
  expect(window.location.search).toBe("");
});

it("offers to share an answer that has a link", async () => {
  const writeText = vi.fn(async () => {});
  vi.stubGlobal("navigator", { ...navigator, platform: "Linux", clipboard: { writeText } });
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  mockApi(() => streamResponse(sseBody([{ event: "answer", data: answer({ share: "abc.def" }) }])));
  render(<Chat />);
  ask("When does the pit lane open?");
  fireEvent.click(await screen.findByRole("button", { name: "Share answer" }));
  expect(await screen.findByRole("button", { name: "Link copied" })).toBeTruthy();
  expect(writeText).toHaveBeenCalledWith("http://localhost:3000/answer/abc.def");
});
