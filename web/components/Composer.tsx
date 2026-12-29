"use client";

import { useEffect, useRef, useState } from "react";

const MAX_CHARS = 1000;

export function Composer({
  onSend,
  busy,
  followUp,
  initial = "",
  onType,
}: {
  onSend: (question: string) => void;
  busy: boolean;
  followUp: boolean;
  initial?: string;
  onType?: () => void;
}) {
  const [text, setText] = useState(initial);
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);

  const question = text.trim();
  const canSend = !busy && question.length >= 3;

  function submit() {
    if (!canSend) return;
    onSend(question);
    setText("");
  }

  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <label htmlFor="question" className="visually-hidden">
        Question
      </label>
      <textarea
        id="question"
        ref={ref}
        rows={1}
        value={text}
        maxLength={MAX_CHARS}
        placeholder={followUp ? "Ask a follow-up…" : "Ask about the rules…"}
        autoFocus={!!initial}
        onChange={(e) => {
          setText(e.target.value);
          onType?.();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
      />
      <button type="submit" disabled={!canSend} aria-label={busy ? "Answering" : undefined}>
        {busy ? "…" : "Ask"}
      </button>
    </form>
  );
}
