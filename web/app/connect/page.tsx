import type { Metadata } from "next";
import { CopyText } from "@/components/CopyText";
import { PageHeader } from "@/components/PageHeader";
import { type Call, RadioConsole } from "@/components/RadioConsole";
import connect from "@/data/connect.json";
import { MCP_URL } from "@/lib/mcp";
import { REPOSITORY } from "@/lib/site";

export const metadata: Metadata = {
  title: "The F1 rulebook in your own assistant · PitWall",
  description: "Claude, ChatGPT and code editors can look F1 rules up in PitWall themselves, through MCP. Free, without an account.",
};

const json = (value: object) => JSON.stringify(value, null, 2);

const ASSISTANTS: { name: string; how: React.ReactNode; copy?: { text: string; label: string } }[] = [
  {
    name: "Claude",
    how: (
      <>
        Open Connectors in the settings, choose &quot;Add custom connector&quot; and paste the address. The free plan
        allows one. (<a href="https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors">Claude&apos;s guide</a>)
      </>
    ),
  },
  {
    name: "ChatGPT",
    how: (
      <>
        Add a custom MCP server with the address, and choose &quot;No authentication&quot;. Which plans have this, and where,
        still changes. (<a href="https://developers.openai.com/api/docs/guides/developer-mode">OpenAI&apos;s guide</a>)
      </>
    ),
  },
  {
    name: "Claude Code",
    how: "Run this in a terminal:",
    copy: { text: `claude mcp add --transport http pitwall ${MCP_URL}`, label: "the command for Claude Code" },
  },
  {
    name: "VS Code",
    how: (
      <>
        Put this in <code>.vscode/mcp.json</code> in your project:
      </>
    ),
    copy: { text: json({ servers: { pitwall: { type: "http", url: MCP_URL } } }), label: "the settings for VS Code" },
  },
  {
    name: "Cursor",
    how: (
      <>
        Put this in <code>~/.cursor/mcp.json</code>:
      </>
    ),
    copy: { text: json({ mcpServers: { pitwall: { url: MCP_URL } } }), label: "the settings for Cursor" },
  },
];

export default function ConnectPage() {
  return (
    <div className="page">
      <PageHeader />
      <main id="content" className="page-main connect">
        <h1>Put your assistant on the pit wall radio</h1>
        <p className="lede">
          Claude, ChatGPT and most code editors can ask PitWall themselves. They get the rule word for word, with its
          number, its page and what changes next season, instead of guessing from memory.
        </p>
        <CopyText text={MCP_URL} label="the address" />
        <p className="fine">Paste this address into your assistant. It is free, needs no account, and only reads.</p>

        <h2>What your assistant hears</h2>
        <RadioConsole calls={connect.calls as Call[]} />

        <h2>Connect yours</h2>
        <div className="assistants">
          {ASSISTANTS.map(({ name, how, copy }, i) => (
            <details key={name} name="assistant" open={i === 0}>
              <summary>{name}</summary>
              <p>{how}</p>
              {copy && <CopyText {...copy} />}
            </details>
          ))}
        </div>
        <p className="after">
          Then ask, for example: <q>Which F1 rules about the floor change in 2027? Use PitWall.</q>
        </p>

        <h2>Good to know</h2>
        <ul className="notes">
          <li>The first call after a quiet spell can take most of a minute, as the free server sleeps when nobody asks.</li>
          <li>What your assistant asks here isn&apos;t kept.</li>
          <li>
            PitWall gives it the rules. The answer you read is still your assistant&apos;s own, so open the link to the
            FIA&apos;s PDF when it matters.
          </li>
          <li>
            It also runs on your own computer: see <a href={`${REPOSITORY}#use-it-from-another-assistant`}>the readme</a>.
          </li>
        </ul>
      </main>
      <footer className="page-footer">
        <a href={REPOSITORY}>Code on GitHub</a> · Not affiliated with the FIA.
      </footer>
    </div>
  );
}
