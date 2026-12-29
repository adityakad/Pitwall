"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { spoken } from "@/lib/answerText";
import { ApiError, type Verdict, checkHealth, streamAsk } from "@/lib/api";
import { RULE_LINES } from "@/lib/atlas";
import { EXAMPLES, loadPrepared, preparedAnswer } from "@/lib/prepared";
import { PARTS, type PartKey } from "@/lib/scene/parts";
import {
  type AssistantMessage,
  type Conversation,
  type Message,
  historyFor,
  load,
  newId,
  save,
  titleFrom,
} from "@/lib/conversations";
import { AnswerView } from "./AnswerView";
import { CommandPalette } from "./CommandPalette";
import { Composer } from "./Composer";
import { History } from "./History";
import { type PendingState, Progress } from "./Progress";
import { SiteNav } from "./SiteNav";
import { StartLights } from "./StartLights";
import { UrlRequest } from "./UrlRequest";

const Scene = dynamic(() => import("./Scene"), {
  ssr: false,
  loading: () => <div className="scene" data-scene />, // the lines wait for it: lib/flight
});

type Health = "checking" | "ok" | "waking";

interface Pending extends PendingState {
  conversationId: string;
  messageId: string;
}

export function Chat() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [health, setHealth] = useState<Health>("checking");
  const [recorded, setRecorded] = useState(false); // the API keeps questions, to find gaps
  const [historyOpen, setHistoryOpen] = useState(false);
  const [prefill, setPrefill] = useState("");
  const [hovered, setHovered] = useState<string | null>(null); // entry id, in an answer or on the map
  const [keys, setKeys] = useState(0); // key presses: the car's throttle
  const [freshId, setFreshId] = useState<string | null>(null); // the answer that just arrived
  const [hasScene, setHasScene] = useState(true);
  const [part, setPart] = useState<PartKey | null>(null); // part of the car asked for by a link
  const endRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Stored conversations load after mount, so the server render and first paint agree. The open
  // conversation is in the URL (?c=...), so reloading, or coming back from an article, returns to
  // it.
  useEffect(() => {
    const stored = load();
    setConversations(stored);
    const url = new URL(window.location.href);
    const open = url.searchParams.get("c");
    if (open && stored.some((c) => c.id === open)) setActiveId(open);
    else if (open) setUrl(null);
  }, []);

  const open = useCallback((id: string | null) => {
    setActiveId(id);
    setHistoryOpen(false);
    setHovered(null);
    setUrl(id);
  }, []);

  // Links from elsewhere bring a question ready to send (?ask=...), or point at a part of the car
  // (?part=...). Both start from the front page, also when a conversation is open.
  const onRequest = useCallback(
    (asked: { ask: string | null; part: string | null }) => {
      open(null);
      if (asked.ask) setPrefill(asked.ask.slice(0, 1000));
      setPart(PARTS.find((p) => p.key === asked.part)?.key ?? null);
    },
    [open],
  );

  useEffect(() => void loadPrepared(), []); // so that a suggested question answers at once

  // The free API host sleeps when idle: wake it as soon as the page opens, and say so if slow.
  useEffect(() => {
    const controller = new AbortController();
    const slow = setTimeout(() => setHealth((h) => (h === "checking" ? "waking" : h)), 2500);
    (async () => {
      for (let attempt = 0; attempt < 30 && !controller.signal.aborted; attempt++) {
        const up = await checkHealth(controller.signal);
        if (up) {
          setHealth("ok");
          setRecorded(!!up.records_questions);
          return;
        }
        await new Promise((r) => setTimeout(r, 3000));
      }
    })();
    return () => {
      controller.abort();
      clearTimeout(slow);
    };
  }, []);

  const active = conversations.find((c) => c.id === activeId) ?? null;
  const messages = active?.messages ?? [];
  const talking = messages.length > 0;
  const waiting = pending?.conversationId === activeId ? pending : null;
  const arrived = messages.find((m): m is AssistantMessage => m.id === freshId && m.role === "assistant")?.response;

  // The map follows the newest question: what the search found, then what the answer cites.
  const newest = messages.at(-1);
  const answered = newest?.role === "assistant" ? newest : undefined;
  const found = useMemo(
    () => [...new Set(waiting ? waiting.passages.map((p) => p.entry_id) : answered?.response?.read_entry_ids)],
    [waiting, answered],
  );
  const cited = useMemo(
    () => [...new Set(answered?.response?.citations.map((c) => c.entry_id))],
    [answered],
  );

  // Follow the conversation: progress stays in view, and a new answer is read from its start.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pending?.stage]);
  useEffect(() => {
    if (freshId) document.getElementById(`message-${freshId}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [freshId]);

  const update = useCallback((id: string, change: (c: Conversation) => Conversation) => {
    setConversations((all) => save(all.map((c) => (c.id === id ? change(c) : c))));
  }, []);

  const send = useCallback(
    async (question: string, base: Conversation | null, fresh = false) => {
      if (pending) return;
      const now = Date.now();
      const conversation: Conversation = base ?? {
        id: newId(),
        title: titleFrom(question),
        createdAt: now,
        updatedAt: now,
        messages: [],
      };
      const history = historyFor(conversation.messages);
      const userMessage: Message = { id: newId(), role: "user", content: question };
      const reply: AssistantMessage = { id: newId(), role: "assistant" };
      const started: Conversation = {
        ...conversation,
        updatedAt: now,
        messages: [...conversation.messages, userMessage, reply],
      };
      setConversations((all) => save([started, ...all.filter((c) => c.id !== started.id)]));
      open(started.id);
      setPending({
        conversationId: started.id,
        messageId: reply.id,
        stage: null,
        rewritten: null,
        passages: [],
      });

      const controller = new AbortController();
      abortRef.current = controller;
      const finish = (patch: Partial<AssistantMessage>) =>
        update(started.id, (c) => ({
          ...c,
          updatedAt: Date.now(),
          messages: c.messages.map((m) => (m.id === reply.id ? { ...m, ...patch } : m)),
        }));
      try {
        const ready = history.length || fresh ? null : await preparedAnswer(question);
        const response = ready ?? await streamAsk(
          question,
          history,
          (ev) =>
            setPending((p) => {
              if (!p) return p;
              if (ev.event === "stage") return { ...p, stage: ev.data.stage };
              if (ev.event === "rewritten") return { ...p, rewritten: ev.data.question };
              if (ev.event === "sources") return { ...p, passages: ev.data.passages };
              return p;
            }),
          controller.signal,
          fresh,
        );
        finish({ response });
        setFreshId(reply.id);
        if (!ready) setHealth("ok");
      } catch (err) {
        if (controller.signal.aborted) return;
        const error =
          err instanceof ApiError
            ? { status: err.status, detail: err.message }
            : { status: 0, detail: "Something went wrong. Please retry." };
        finish({ error });
      } finally {
        setPending(null);
        abortRef.current = null;
      }
    },
    [pending, update, open],
  );

  function retry(messageId: string, fresh = false) {
    if (!active) return;
    const i = active.messages.findIndex((m) => m.id === messageId);
    const question = active.messages[i - 1];
    if (i < 1 || question.role !== "user") return;
    const trimmed = { ...active, messages: active.messages.slice(0, i - 1) };
    void send(question.content, trimmed, fresh);
  }

  function judge(messageId: string, verdict: Verdict) {
    if (!active) return;
    update(active.id, (c) => ({
      ...c,
      messages: c.messages.map((m) => (m.id === messageId && m.role === "assistant" ? { ...m, verdict } : m)),
    }));
  }

  function startNew() {
    abortRef.current?.abort();
    open(null);
  }

  function remove(id: string) {
    if (pending?.conversationId === id) abortRef.current?.abort();
    setConversations((all) => save(all.filter((c) => c.id !== id)));
    if (activeId === id) open(null);
  }

  return (
    <div className={talking ? "app talking" : "app landing"}>
      <UrlRequest onRequest={onRequest} />
      <header className="topbar">
        <Link href="/" className="brand" onClick={startNew}>
          Pit<span>Wall</span>
        </Link>
        {talking && (
          <button type="button" className="new-question" onClick={startNew}>
            New <span>question</span>
          </button>
        )}
        {conversations.length > 0 && (
          <button type="button" className="history" aria-expanded={historyOpen} onClick={() => setHistoryOpen(true)}>
            History
          </button>
        )}
        <CommandPalette />
        <SiteNav current="ask" />
      </header>

      <main id="content" className="column">
        {health === "waking" && (
          <p className="wake" role="status">
            <b>Tyre warmers on.</b> The free server cools down when nobody asks and needs about 40
            seconds to warm up. Suggested questions answer at once. Your own is answered as soon as
            it&apos;s ready, so ask away.
          </p>
        )}

        {/* read out by a screen reader when an answer arrives; the rest is there to browse */}
        <p className="visually-hidden" role="status">
          {arrived && spoken(arrived)}
        </p>

        {talking ? (
          <div className="thread">
            <h1 className="visually-hidden">Questions and answers</h1>
            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="message user">
                  <h2>{m.content}</h2>
                </div>
              ) : (
                <div key={m.id} id={`message-${m.id}`} className="message assistant">
                  {m.response ? (
                    <AnswerView
                      response={m.response}
                      messageId={m.id}
                      fresh={m.id === freshId}
                      hovered={hovered}
                      onHover={setHovered}
                      verdict={m.verdict}
                      onAskAgain={pending || m !== newest ? undefined : () => retry(m.id, true)}
                      onVerdict={recorded ? (verdict) => judge(m.id, verdict) : undefined}
                    />
                  ) : m.error ? (
                    <div className="error" role="alert">
                      <p>{m.error.detail}</p>
                      {m.error.status !== 429 && (
                        <button type="button" onClick={() => retry(m.id)} disabled={!!pending}>
                          Retry
                        </button>
                      )}
                    </div>
                  ) : pending?.messageId === m.id ? (
                    <Progress state={pending} />
                  ) : (
                    <div className="error">
                      <p>This answer was interrupted.</p>
                      <button type="button" onClick={() => retry(m.id)} disabled={!!pending}>
                        Retry
                      </button>
                    </div>
                  )}
                </div>
              ),
            )}
            <div ref={endRef} />
          </div>
        ) : (
          <section className="hero">
            <h1>{hasScene ? "This car is made of rules." : "Ask the rulebook."}</h1>
            <p>
              {hasScene
                ? `Every point is a line of the F1 regulations for 2026 and 2027, all ${RULE_LINES.toLocaleString("en")} of them. `
                : "PitWall knows all six sections of the F1 regulations, for 2026 and 2027. "}
              Ask a question and PitWall finds the lines that answer it, quotes them word for word, and
              tells you when the rules don&apos;t say.
            </p>
          </section>
        )}

        <div className="composer-wrap">
          <Composer
            key={prefill}
            initial={prefill}
            busy={!!pending}
            followUp={talking}
            onSend={(q) => void send(q, active)}
            onType={() => setKeys((n) => n + 1)}
          />
        </div>

        {!talking && (
          <ul className="examples" aria-label="Examples">
            {EXAMPLES.map((ex) => (
              <li key={ex.question}>
                <button type="button" onClick={() => void send(ex.question, null)}>
                  {ex.question}
                  {ex.note && <span className="note"> ({ex.note})</span>}
                </button>
              </li>
            ))}
            <li className="to-start first">
              <Link href="/was-that-legal">
                <span className="mini-panel" aria-hidden="true" />
                Was that legal?
              </Link>
            </li>
            <li className="to-start">
              <Link href="/daily">
                <span className="mini-mark" aria-hidden="true">
                  ?
                </span>
                Today&apos;s question
              </Link>
            </li>
            <li className="to-start">
              <Link href="/start">
                <StartLights lit={5} />
                Take the start yourself
              </Link>
            </li>
            <li className="to-start">
              <Link href="/car">
                <svg className="mini-box" viewBox="0 0 40 24" aria-hidden="true">
                  <path d="M2 10 24 15 24 22 2 17ZM2 10 16 3 38 7 24 15M38 7V14L24 22" />
                </svg>
                The boxes a car has to fit in
              </Link>
            </li>
            <li className="to-start">
              <Link href="/connect">
                <span className="mini-wave" aria-hidden="true">
                  {[3, 7, 12, 5, 16, 9, 4, 13, 6].map((height, i) => (
                    <i key={i} style={{ height }} />
                  ))}
                </span>
                Ask from Claude or ChatGPT
              </Link>
            </li>
          </ul>
        )}
        <p className="disclaimer">
          Not affiliated with the FIA. Check the official documents before relying on an answer.
          {recorded && " Questions are kept, without who asked them, to find what PitWall can't answer yet."}
        </p>
      </main>

      {hasScene && (
        <Scene
          mode={talking ? "map" : "car"}
          searching={!!waiting && waiting.passages.length === 0}
          settled={talking && !waiting}
          found={found}
          cited={cited}
          hovered={hovered}
          throttle={keys}
          show={part}
          onHover={setHovered}
          onAsk={(q) => void send(q, null)}
          onUnavailable={() => setHasScene(false)}
        />
      )}

      {historyOpen && (
        <History
          conversations={conversations}
          activeId={activeId}
          onOpen={open}
          onDelete={remove}
          onClose={() => setHistoryOpen(false)}
        />
      )}
    </div>
  );
}

function setUrl(conversationId: string | null) {
  const query = conversationId ? `?c=${encodeURIComponent(conversationId)}` : "";
  window.history.replaceState(null, "", window.location.pathname + query);
}
