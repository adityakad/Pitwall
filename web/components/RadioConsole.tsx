"use client";

import { type FormEvent, type PointerEvent, useEffect, useMemo, useRef, useState } from "react";
import { type Reply, callTool, curl, wave } from "@/lib/mcp";
import { CopyText } from "./CopyText";

export interface Call {
  tool: string;
  arguments: Record<string, string>;
  text: string;
}

const CHANNELS: Record<string, { name: string; argument: string; label: string; hint?: string }> = {
  search_rules: { name: "Search", argument: "query", label: "What to search for" },
  read_rule: { name: "Read a rule", argument: "article", label: "Article number" },
  compare_seasons: { name: "Compare seasons", argument: "article", label: "Article number" },
  list_changes: { name: "What changes", argument: "part", label: "Section, chapter or heading", hint: "all, or C3" },
};
const BARS = 150;
const SLOW = 4000; // the free host sleeps when nobody asks

type State = { kind: "recorded" } | { kind: "sending"; slow: boolean } | { kind: "live"; reply: Reply } | { kind: "failed"; why: string };

/** The four tools as four radio channels. Each opens with a recorded reply; Send makes the real
 * call, from this page to the same server that an assistant talks to. */
export function RadioConsole({ calls }: { calls: Call[] }) {
  const [tool, setTool] = useState(calls[0].tool);
  const [values, setValues] = useState(() =>
    Object.fromEntries(calls.map((c) => [c.tool, c.arguments[CHANNELS[c.tool].argument] ?? ""])),
  );
  const [state, setState] = useState<State>({ kind: "recorded" });
  const request = useRef<AbortController>(undefined);
  const channel = CHANNELS[tool];
  const value = values[tool].trim();
  const args: Record<string, string> = value ? { [channel.argument]: value } : {};
  const recorded = calls.find((c) => c.tool === tool)!;

  useEffect(() => () => request.current?.abort(), []);

  function tune(to: string) {
    request.current?.abort();
    setTool(to);
    setState({ kind: "recorded" });
    setValues((all) => ({ ...all, [to]: calls.find((c) => c.tool === to)!.arguments[CHANNELS[to].argument] ?? "" }));
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    request.current?.abort();
    const mine = (request.current = new AbortController());
    setState({ kind: "sending", slow: false });
    const slow = setTimeout(() => setState({ kind: "sending", slow: true }), SLOW);
    mine.signal.addEventListener("abort", () => clearTimeout(slow));
    try {
      const reply = await callTool(tool, args, mine.signal);
      if (!mine.signal.aborted) setState({ kind: "live", reply });
    } catch {
      if (!mine.signal.aborted) setState({ kind: "failed", why: "No answer. The server may still be starting: try again in a minute." });
    } finally {
      clearTimeout(slow);
    }
  }

  const status =
    state.kind === "sending" ? (state.slow ? "Waking the server, which sleeps when nobody asks. This can take a minute." : "Sending")
    : state.kind === "failed" ? state.why
    : state.kind === "live" ? `Live, in ${state.reply.ms} ms${state.reply.mistaken ? ". The tool says what was wrong, so the assistant can put it right" : ""}`
    : "Recorded earlier. Send makes the real call";
  const text = state.kind === "live" ? state.reply.text : recorded.text;

  return (
    <section className="radio" aria-label="Try the tools">
      <div className="filters" role="group" aria-label="Tool">
        {calls.map((c) => (
          <button key={c.tool} type="button" aria-pressed={c.tool === tool} onClick={() => tune(c.tool)}>
            {CHANNELS[c.tool].name}
          </button>
        ))}
      </div>

      <form className="radio-call" onSubmit={(e) => void send(e)}>
        <span className="radio-who">Your assistant</span>
        <span className="radio-line">
          <code>{tool}</code>
          <label>
            <span className="visually-hidden">{channel.label}</span>
            <input
              value={values[tool]}
              onChange={(e) => setValues({ ...values, [tool]: e.target.value })}
              placeholder={channel.hint}
              required={!channel.hint}
              minLength={2}
              maxLength={channel.argument === "query" ? 300 : 60}
              spellCheck={false}
              autoComplete="off"
              enterKeyHint="send"
            />
          </label>
          <button type="submit">Send</button>
        </span>
      </form>

      <div className="radio-reply" data-state={state.kind}>
        <p className="radio-who">
          PitWall <span role="status">{status}</span>
        </p>
        <Transcript key={`${tool}:${state.kind === "live" ? state.reply.ms : ""}`} text={text} quiet={state.kind === "sending"} />
      </div>

      <details className="radio-wire">
        <summary>The same call from a terminal</summary>
        <CopyText text={curl(tool, args)} label="the command" />
      </details>
    </section>
  );
}

/** What came back, as a sound wave of its words: point along it to follow the text. */
function Transcript({ text, quiet }: { text: string; quiet: boolean }) {
  const [at, setAt] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const lines = useMemo(() => {
    let n = 0;
    return text.split("\n").map((line) => ({
      heading: /^#+ /.test(line),
      words: line.replace(/^#+ /, "").split(/\s+/).filter(Boolean).map((word) => ({ word, n: n++ })),
    }));
  }, [text]);
  const bars = useMemo(() => wave(lines.flatMap((l) => l.words.map((w) => w.word)), BARS), [lines]);
  const spoken = at === null ? null : bars[at];

  function point(event: PointerEvent<HTMLDivElement>) {
    const { left, width } = event.currentTarget.getBoundingClientRect();
    const i = Math.max(0, Math.min(bars.length - 1, Math.floor(((event.clientX - left) / width) * bars.length)));
    setAt(i);
    const word = box.current?.querySelector<HTMLElement>(`[data-n="${bars[i].from}"]`);
    if (word && box.current) box.current.scrollTop = word.offsetTop - box.current.clientHeight / 2;
  }

  return (
    <>
      <div
        className={quiet ? "radio-wave quiet" : "radio-wave"}
        aria-hidden="true"
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setAt(null)}
      >
        {bars.map((bar, i) => (
          <i
            key={i}
            className={at !== null && i > at ? "unsaid" : undefined}
            style={{ "--h": bar.height, "--i": i } as React.CSSProperties}
          />
        ))}
      </div>
      <div className="radio-text" ref={box} tabIndex={0} role="region" aria-label="What the assistant gets">
        {lines.map((line, i) => (
          <p key={i} className={line.heading ? "heading" : undefined}>
            {line.words.map(({ word, n }) => (
              <span key={n} data-n={n} className={spoken && n >= spoken.from && n < spoken.to ? "spoken" : undefined}>
                {word}{" "}
              </span>
            ))}
          </p>
        ))}
      </div>
    </>
  );
}
