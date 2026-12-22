"use client";

import { useEffect, useRef } from "react";
import type { Conversation } from "@/lib/conversations";

/** Earlier conversations, in a drawer over the page. */
export function History({
  conversations,
  activeId,
  onOpen,
  onDelete,
  onClose,
}: {
  conversations: Conversation[];
  activeId: string | null;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      before?.focus?.();
    };
  }, []);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" aria-label="Conversations">
        <header>
          <h2>Your questions</h2>
          <button ref={closeRef} type="button" onClick={onClose}>
            Close
          </button>
        </header>
        {conversations.length > 0 ? (
          <ul className="conversation-list">
            {conversations.map((c) => (
              <li key={c.id} className={c.id === activeId ? "current" : ""}>
                <button type="button" className="conversation" onClick={() => onOpen(c.id)}>
                  {c.title}
                </button>
                <button type="button" className="delete" aria-label={`Delete "${c.title}"`} onClick={() => onDelete(c.id)}>
                  Delete
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="drawer-empty">Nothing yet.</p>
        )}
        <p className="drawer-note">Kept in this browser only.</p>
      </aside>
    </>
  );
}
