// Conversations live in the browser (localStorage): no accounts, nothing stored on the server.

import type { AskResponse, Turn } from "./types";

export interface UserMessage {
  id: string;
  role: "user";
  content: string;
}

export interface AssistantMessage {
  id: string;
  role: "assistant";
  response?: AskResponse;
  error?: { status: number; detail: string };
  verdict?: "right" | "wrong"; // what the visitor said of it
}

export type Message = UserMessage | AssistantMessage;

export interface Conversation {
  id: string;
  title: string;
  createdAt: number;
  updatedAt: number;
  messages: Message[];
}

export const STORAGE_KEY = "pitwall:conversations:v1";
export const MAX_CONVERSATIONS = 30;
export const HISTORY_TURNS = 6; // earlier turns sent with a follow-up

export function newId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function titleFrom(question: string): string {
  const flat = question.replace(/\s+/g, " ").trim();
  return flat.length > 60 ? `${flat.slice(0, 57).trimEnd()}…` : flat;
}

/** Earlier turns for the API: questions and the answers given. Errors are left out, and a
 * question whose answer failed is dropped with it, so the model never sees a dangling turn. */
export function historyFor(messages: Message[], limit = HISTORY_TURNS): Turn[] {
  const turns: Turn[] = [];
  for (let i = 0; i < messages.length; i++) {
    const m = messages[i];
    const next = messages[i + 1];
    if (m.role === "user" && next?.role === "assistant" && next.response) {
      turns.push({ role: "user", content: m.content });
      turns.push({ role: "assistant", content: next.response.answer });
    }
  }
  return turns.slice(-limit);
}

export function load(storage: Storage | undefined = globalThis.localStorage): Conversation[] {
  try {
    const raw = storage?.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter(isConversation) : [];
  } catch {
    return []; // corrupt or blocked storage: start fresh rather than break the page
  }
}

export function save(
  conversations: Conversation[],
  storage: Storage | undefined = globalThis.localStorage,
): Conversation[] {
  const kept = [...conversations]
    .filter((c) => c.messages.length > 0)
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .slice(0, MAX_CONVERSATIONS);
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(kept));
  } catch {
    // quota exceeded or private mode: the chat still works for this visit
  }
  return kept;
}

function isConversation(value: unknown): value is Conversation {
  const c = value as Conversation;
  return (
    typeof c === "object" &&
    c !== null &&
    typeof c.id === "string" &&
    typeof c.title === "string" &&
    Array.isArray(c.messages)
  );
}
