"use client";

import { useEffect, useRef, useState } from "react";

interface Props {
  href: string; // within this site
  title: string;
  text?: string; // goes along with the link
  label?: string;
}

/** Shares a link to something here: through the phone's own menu, else by copying it. */
export function ShareButton({ href, title, text, label = "Share answer" }: Props) {
  const [state, setState] = useState<"idle" | "copied" | "manual">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const url = () => new URL(href, window.location.origin).href;

  useEffect(() => () => clearTimeout(timer.current), []);

  async function share() {
    if (navigator.share && window.matchMedia("(pointer: coarse)").matches) {
      // closing the menu without choosing rejects: nothing to do then
      return navigator.share({ title, text, url: url() }).catch(() => {});
    }
    try {
      await navigator.clipboard.writeText(text ? `${text}\n${url()}` : url());
      setState("copied");
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setState("idle"), 2500);
    } catch {
      setState("manual"); // no permission to copy: show the link
    }
  }

  if (state === "manual") {
    return <input className="share-link" readOnly aria-label="Link to share" value={url()} autoFocus onFocus={(e) => e.target.select()} />;
  }
  return (
    <>
      <button type="button" className="share" onClick={() => void share()}>
        {state === "copied" ? "Link copied" : label}
      </button>
      <span role="status" className="visually-hidden">
        {state === "copied" ? "Link copied" : ""}
      </span>
    </>
  );
}
