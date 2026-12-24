// The rulebook's MCP server, called the way an assistant calls it: one request per tool call.

import { API_URL } from "./api";

export const MCP_URL = `${API_URL}/mcp`;
const PROTOCOL = "2026-07-28";

export type Arguments = Record<string, string>;
export interface Reply {
  text: string;
  mistaken: boolean; // the tool ran, and explains what was wrong with the call
  ms: number;
}

/** The request for one call. The protocol wants its name in the headers as well. */
export function toolCall(name: string, args: Arguments) {
  return {
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": PROTOCOL,
      "Mcp-Method": "tools/call",
      "Mcp-Name": name,
    },
    body: {
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: {
        name,
        arguments: args,
        _meta: {
          "io.modelcontextprotocol/protocolVersion": PROTOCOL,
          "io.modelcontextprotocol/clientInfo": { name: "pitwall-web", version: "1" },
          "io.modelcontextprotocol/clientCapabilities": {},
        },
      },
    },
  };
}

export async function callTool(name: string, args: Arguments, signal?: AbortSignal): Promise<Reply> {
  const { headers, body } = toolCall(name, args);
  const from = performance.now();
  const response = await fetch(MCP_URL, { method: "POST", headers, body: JSON.stringify(body), signal });
  const answer = await response.json();
  const text = answer.result?.content?.[0]?.text;
  if (typeof text !== "string") throw new Error(answer.error?.message ?? `The server answered ${response.status}.`);
  return {
    text: text.replace(/^Error executing tool \w+: /, ""),
    mistaken: !!answer.result.isError,
    ms: Math.round(performance.now() - from),
  };
}

/** The same call from a terminal. Clients from before July 2026 send no headers of their own. */
export function curl(name: string, args: Arguments, url = MCP_URL): string {
  const body = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } });
  return [
    `curl ${url}`,
    `-H 'Content-Type: application/json'`,
    `-H 'Accept: application/json, text/event-stream'`,
    `-d '${body.replaceAll("'", "'\\''")}'`,
  ].join(" \\\n  ");
}

export interface Bar {
  height: number; // 0 to 1
  from: number; // the words it stands for: from, up to but not including to
  to: number;
}

/** A text as a sound wave: a bar per word, as tall as the word is long. A long text shares its
 * words among `most` bars, each as tall as its first word: an average would flatten the wave. */
export function wave(words: string[], most: number): Bar[] {
  const count = Math.min(words.length, most);
  return Array.from({ length: count }, (_, i) => {
    const from = Math.floor((i * words.length) / count);
    const to = Math.floor(((i + 1) * words.length) / count);
    return { height: Math.min(words[from].length, 12) / 12, from, to };
  });
}
