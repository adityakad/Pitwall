"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { type Term, entryHref } from "@/lib/regulations";

const LONG = 420; // characters of a definition shown before "Read the full definition"

interface Open {
  term: Term;
  link: HTMLElement;
  left: number;
  top: number;
}

/** The regulation text, with one card that explains whichever defined term is pointed at, focused
 * or tapped. The terms are links to their definitions, so nothing is lost without it. */
export function TermCards({ terms, children }: { terms: Term[]; children: React.ReactNode }) {
  const [open, setOpen] = useState<Open | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const touch = useRef(false);
  const id = useId();

  const termAt = (target: EventTarget) => (target as Element).closest?.<HTMLElement>("[data-term]");

  function show(link: HTMLElement) {
    clearTimeout(timer.current);
    const term = terms[Number(link.dataset.term)];
    if (!term || !root.current) return;
    const box = root.current.getBoundingClientRect();
    // a term can wrap: hang the card on its first line
    const at = link.getClientRects()[0] ?? link.getBoundingClientRect();
    setOpen({ term, link, left: at.left - box.left, top: at.bottom - box.top });
  }

  /** Leaves time to move the pointer onto the card. */
  function later(what: () => void, ms: number) {
    clearTimeout(timer.current);
    timer.current = setTimeout(what, ms);
  }

  useEffect(() => () => clearTimeout(timer.current), []);

  useEffect(() => {
    if (!open) return;
    open.link.setAttribute("aria-describedby", id);
    // keep the card inside the text, and above the term when there is no room below
    const el = card.current!;
    const room = root.current!.clientWidth - el.offsetWidth;
    el.style.left = `${Math.max(0, Math.min(open.left, room))}px`;
    const line = open.link.getClientRects()[0]?.height ?? 0;
    const below = root.current!.getBoundingClientRect().top + open.top + el.offsetHeight + 16 < window.innerHeight;
    el.style.top = `${below ? open.top + 6 : open.top - line - el.offsetHeight - 6}px`;
    el.style.visibility = "visible";

    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key !== "Escape" : el.contains(e.target as Node) || termAt(e.target!)) return;
      setOpen(null);
    };
    document.addEventListener("keydown", close);
    document.addEventListener("pointerdown", close);
    return () => {
      open.link.removeAttribute("aria-describedby");
      document.removeEventListener("keydown", close);
      document.removeEventListener("pointerdown", close);
    };
  }, [open, id]);

  const { text = "", entry_id = "" } = open?.term ?? {};
  const flat = text.replace(/\s+/g, " ").trim();

  return (
    <div
      ref={root}
      className="entry-text"
      onPointerDown={(e) => (touch.current = e.pointerType !== "mouse")}
      onPointerOver={(e) => {
        if (e.pointerType !== "mouse") return;
        const link = termAt(e.target);
        if (link && link !== open?.link) later(() => show(link), open ? 60 : 180);
        else if (link || card.current?.contains(e.target as Node)) clearTimeout(timer.current);
        else if (open) later(() => setOpen(null), 220);
        else clearTimeout(timer.current);
      }}
      onPointerLeave={(e) => e.pointerType === "mouse" && later(() => setOpen(null), 220)}
      onFocus={(e) => {
        const link = termAt(e.target);
        if (link && !touch.current) show(link);
      }}
      onBlur={(e) => {
        if (!card.current?.contains(e.relatedTarget as Node) && !touch.current) setOpen(null);
      }}
      onClickCapture={(e) => {
        // On a touch screen the first tap explains; the card has the link.
        const link = termAt(e.target);
        if (!link || !touch.current) return;
        e.preventDefault();
        e.stopPropagation();
        if (open?.link === link) setOpen(null);
        else show(link);
      }}
    >
      {children}
      {open && (
        <div ref={card} id={id} role="tooltip" className="term-card" style={{ visibility: "hidden" }}>
          <p>{flat.length > LONG ? `${flat.slice(0, LONG).replace(/\s\S*$/, "")} …` : flat}</p>
          <Link href={entryHref(entry_id)}>
            {flat.length > LONG ? "Read the full definition" : `Defined in ${entry_id.split(":")[1].split("@")[0]}`}
          </Link>
        </div>
      )}
    </div>
  );
}
