import { LOG, issueHref, issueName, longDate, tallyOf } from "@/lib/log";
import { SITE } from "@/lib/site";

export const dynamic = "force-static";

const escaped = (text: string) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;");

/** The log for feed readers (Atom), newest first. */
export function GET() {
  const issues = [...LOG].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 30);
  const entries = issues.map((issue) => {
    const url = SITE + issueHref(issue.slug);
    const what = issue.before ? `${tallyOf(issue)}.` : `From ${longDate(issue.date)}.`;
    return `  <entry>
    <id>${url}</id>
    <title>${escaped(issueName(issue))}</title>
    <link href="${url}"/>
    <updated>${issue.date}T00:00:00Z</updated>
    <summary>${escaped(what)}</summary>
  </entry>`;
  });
  const feed = `<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>${SITE}/regulations/log</id>
  <title>PitWall: the F1 rulebook log</title>
  <subtitle>Every issue of the FIA Formula 1 Regulations, and what it changed</subtitle>
  <link href="${SITE}/regulations/log"/>
  <link rel="self" href="${SITE}/regulations/log/feed.xml"/>
  <updated>${issues[0].date}T00:00:00Z</updated>
  <author><name>PitWall</name></author>
${entries.join("\n")}
</feed>
`;
  return new Response(feed, { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
}
