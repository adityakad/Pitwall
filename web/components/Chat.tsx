"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, checkHealth, streamAsk } from "@/lib/api";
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
import { Composer } from "./Composer";
import { type PendingState, Progress } from "./Progress";
import { SiteNav } from "./SiteNav";

export const EXAMPLES: { question: string; note?: string }[] = [
  { question: "How many drivers can a team use in a season?" },
  { question: "When is the pit lane exit opened before the race?" },
  { question: "What is the maximum wheelbase of the car?" },
  { question: "What happens if a driver enters a closed pit lane?" },
  { question: "How many sets of dry tyres does each driver get?" },
  { question: "Who won the 2023 Monaco Grand Prix?", note: "not in the rules" },
];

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
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [prefill, setPrefill] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Stored conversations load after mount, so the server render and first paint agree.
  useEffect(() => setConversations(load()), []);

  // "Ask about this article" links open the chat with a question ready to send (?ask=...).
  useEffect(() => {
    const url = new URL(window.location.href);
    const ask = url.searchParams.get("ask");
    if (!ask) return;
    setPrefill(ask.slice(0, 1000));
    url.searchParams.delete("ask");
    window.history.replaceState(null, "", url.pathname + url.search);
  }, []);

  // The free API host sleeps when idle: wake it as soon as the page opens, and say so if slow.
  useEffect(() => {
    const controller = new AbortController();
    const slow = setTimeout(() => setHealth((h) => (h === "checking" ? "waking" : h)), 2500);
    (async () => {
      for (let attempt = 0; attempt < 30 && !controller.signal.aborted; attempt++) {
        if (await checkHealth(controller.signal)) {
          setHealth("ok");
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

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pending?.stage]);

  const update = useCallback((id: string, change: (c: Conversation) => Conversation) => {
    setConversations((all) => save(all.map((c) => (c.id === id ? change(c) : c))));
  }, []);

  const send = useCallback(
    async (question: string, base: Conversation | null) => {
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
      setActiveId(started.id);
      setSidebarOpen(false);
      setPending({
        conversationId: started.id,
        messageId: reply.id,
        stage: null,
        rewritten: null,
        passages: [],
        followUp: history.length > 0,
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
        const response = await streamAsk(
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
        );
        finish({ response });
        setHealth("ok");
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
    [pending, update],
  );

  function retry(messageId: string) {
    if (!active) return;
    const i = active.messages.findIndex((m) => m.id === messageId);
    const question = active.messages[i - 1];
    if (i < 1 || question.role !== "user") return;
    const trimmed = { ...active, messages: active.messages.slice(0, i - 1) };
    void send(question.content, trimmed);
  }

  function startNew() {
    abortRef.current?.abort();
    setActiveId(null);
    setSidebarOpen(false);
  }

  function remove(id: string) {
    if (pending?.conversationId === id) abortRef.current?.abort();
    setConversations((all) => save(all.filter((c) => c.id !== id)));
    if (activeId === id) setActiveId(null);
  }

  return (
    <div className="app">
      <aside className={sidebarOpen ? "sidebar open" : "sidebar"} aria-label="Conversations">
        <button type="button" className="new-chat" onClick={startNew}>
          + New question
        </button>
        {conversations.length > 0 ? (
          <ul className="conversation-list">
            {conversations.map((c) => (
              <li key={c.id} className={c.id === activeId ? "current" : ""}>
                <button
                  type="button"
                  className="conversation"
                  onClick={() => {
                    setActiveId(c.id);
                    setSidebarOpen(false);
                  }}
                >
                  {c.title}
                </button>
                <button
                  type="button"
                  className="delete"
                  aria-label={`Delete "${c.title}"`}
                  onClick={() => remove(c.id)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="sidebar-empty">Your questions are kept in this browser only.</p>
        )}
      </aside>
      {sidebarOpen && (
        <button
          type="button"
          className="scrim"
          aria-label="Close conversations"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <main className="thread-wrap">
        <header className="topbar">
          <button
            type="button"
            className="menu"
            aria-label="Show conversations"
            onClick={() => setSidebarOpen(true)}
          >
            ☰
          </button>
          <span className="brand">
            Pit<span>Wall</span>
          </span>
          <span className="topbar-note">2026 FIA F1 Sporting &amp; Technical Regulations</span>
          <SiteNav current="ask" />
        </header>

        {health === "waking" && (
          <p className="wake" role="status">
            Waking the server: the free host sleeps when idle, so the first answer can take up
            to a minute.
          </p>
        )}

        <div className="thread">
          {messages.length === 0 ? (
            <section className="empty">
              <h1>
                Ask the rulebook.
                <span> Get the article, with the exact words.</span>
              </h1>
              <p>
                PitWall answers from the official 2026 FIA Formula 1 Sporting and Technical
                Regulations only. Every answer cites its articles, every quote is checked against
                the text, and when the rules don&apos;t cover something, it says so.
              </p>
              <ul className="examples">
                {EXAMPLES.map((ex) => (
                  <li key={ex.question}>
                    <button type="button" onClick={() => void send(ex.question, null)}>
                      {ex.question}
                      {ex.note && <span className="note">{ex.note}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="message user">
                  <p>{m.content}</p>
                </div>
              ) : (
                <div key={m.id} className="message assistant">
                  {m.response ? (
                    <AnswerView response={m.response} messageId={m.id} />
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
            )
          )}
          <div ref={endRef} />
        </div>

        <div className="composer-wrap">
          <Composer
            key={prefill}
            initial={prefill}
            busy={!!pending}
            followUp={messages.length > 0}
            onSend={(q) => void send(q, active)}
          />
          <p className="disclaimer">
            Not affiliated with the FIA. Check the official documents before relying on an answer.
          </p>
        </div>
      </main>
    </div>
  );
}
