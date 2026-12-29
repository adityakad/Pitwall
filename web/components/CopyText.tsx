"use client";

import { useEffect, useRef, useState } from "react";

/** Something to copy, with its button. Without permission to copy, a click selects it. */
export function CopyText({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const box = useRef<HTMLElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 2500);
    } catch {
      window.getSelection()?.selectAllChildren(box.current!);
    }
  }

  return (
    <div className="copy-text">
      {/* wider than a phone: the keyboard can scroll it too */}
      <pre tabIndex={0} role="group" aria-label={label}>
        <code ref={box}>{text}</code>
      </pre>
      <button type="button" onClick={() => void copy()} aria-label={copied ? undefined : `Copy ${label}`}>
        {copied ? "Copied" : "Copy"}
      </button>
      <span role="status" className="visually-hidden">
        {copied ? "Copied" : ""}
      </span>
    </div>
  );
}
