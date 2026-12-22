"use client";

import { useEffect, useRef, useState } from "react";
import { shareHref } from "@/lib/shared";

/** Shares a link that carries the answer: through the phone's own menu, else by copying it. */
export function ShareButton({ token, question }: { token: string; question: string }) {
  const [state, setState] = useState<"idle" | "copied" | "manual">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const url = () => new URL(shareHref(token), window.location.origin).href;

  useEffect(() => () => clearTimeout(timer.current), []);

  async function share() {
    if (navigator.share && window.matchMedia("(pointer: coarse)").matches) {
      // closing the menu without choosing rejects: nothing to do then
      return navigator.share({ title: question, url: url() }).catch(() => {});
    }
    try {
      await navigator.clipboard.writeText(url());
      setState("copied");
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setState("idle"), 2500);
    } catch {
      setState("manual"); // no permission to copy: show the link
    }
  }

  if (state === "manual") {
    return <input className="share-link" readOnly aria-label="Link to this answer" value={url()} autoFocus onFocus={(e) => e.target.select()} />;
  }
  return (
    <>
      <button type="button" className="share" onClick={() => void share()}>
        {state === "copied" ? "Link copied" : "Share answer"}
      </button>
      <span role="status" className="visually-hidden">
        {state === "copied" ? "Link copied" : ""}
      </span>
    </>
  );
}
