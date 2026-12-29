"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { type Atlas, loadAtlas } from "@/lib/atlas";
import { type Destination, destinations, find } from "@/lib/palette";
import { yearLabel } from "@/lib/season";

/** Jump to any article, definition, chapter, part of the car or page: Ctrl+K, or Cmd+K on a Mac. */
export function CommandPalette() {
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [atlas, setAtlas] = useState<Atlas | null>(null);
  const [mac, setMac] = useState(false);
  const [listening, setListening] = useState(false);
  const id = useId();

  const all = useMemo(() => destinations(atlas), [atlas]);
  const found = useMemo(() => {
    const text = query.trim();
    const more: Destination[] =
      text.length < 2
        ? []
        : [
            { kind: "page", label: `Search the text for “${text}”`, detail: "", href: `/regulations/search?q=${encodeURIComponent(text)}` },
            { kind: "page", label: `Ask PitWall “${text}”`, detail: "", href: `/?ask=${encodeURIComponent(text)}` },
          ];
    return [...find(all, query), ...more];
  }, [all, query]);

  function open() {
    if (!dialog.current || dialog.current.open) return;
    setQuery("");
    setActive(0);
    dialog.current.showModal();
    void loadAtlas().then(setAtlas);
  }

  useEffect(() => {
    setMac(/mac|iphone|ipad/i.test(navigator.platform));
    const keys = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== "k" || !(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey) return;
      e.preventDefault();
      if (dialog.current?.open) dialog.current.close();
      else open();
    };
    window.addEventListener("keydown", keys);
    setListening(true);
    return () => window.removeEventListener("keydown", keys);
  }, []);

  useEffect(() => {
    list.current?.children[active]?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  function go(to: Destination | undefined) {
    if (!to) return;
    dialog.current?.close();
    router.push(to.href);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (move) {
      e.preventDefault();
      setActive((i) => (i + move + found.length) % found.length);
    } else if (e.key === "Enter" && !e.nativeEvent.isComposing) {
      e.preventDefault();
      go(found[active]);
    }
  }

  return (
    <>
      <button type="button" className="jump" aria-label="Jump to an article" aria-haspopup="dialog" aria-keyshortcuts={listening ? "Control+K Meta+K" : undefined} onClick={open}>
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="6.8" cy="6.8" r="4.8" />
          <path d="M10.5 10.5 14.5 14.5" />
        </svg>
        <span className="jump-label">Jump to</span>
        {/* written by the stylesheet: it isn't part of the button's name */}
        <kbd aria-hidden="true" data-keys={mac ? "⌘K" : "Ctrl K"} />
      </button>
      <dialog
        ref={dialog}
        className="palette"
        aria-label="Jump to an article"
        onClick={(e) => e.target === e.currentTarget && e.currentTarget.close()}
      >
        <div className="palette-box">
          <input
            role="combobox"
            aria-label="Article number, topic, defined term or part of the car"
            aria-expanded="true"
            aria-controls={`${id}-list`}
            aria-activedescendant={found.length ? `${id}-${active}` : undefined}
            aria-autocomplete="list"
            placeholder="B5.2.2, parc fermé, floor…"
            autoComplete="off"
            spellCheck={false}
            enterKeyHint="go"
            maxLength={200}
            value={query}
            autoFocus
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            onKeyDown={onKeyDown}
          />
          <ul ref={list} id={`${id}-list`} role="listbox" aria-label="Places to go">
            {found.map((d, i) => (
              <li
                key={d.href}
                id={`${id}-${i}`}
                role="option"
                aria-selected={i === active}
                onPointerMove={() => setActive(i)}
                onClick={() => go(d)}
              >
                {d.id && <span className="article-id">{d.id}</span>}
                <span className="palette-label">{d.label}</span>
                {d.year && <span className="badge future">{yearLabel(d.year)}</span>}
                <span className="palette-detail">{d.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      </dialog>
    </>
  );
}
