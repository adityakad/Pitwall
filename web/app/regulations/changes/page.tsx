import type { Metadata } from "next";
import Link from "next/link";
import { EntryText } from "@/components/EntryText";
import { chapterName } from "@/lib/atlas";
import { type ChangedEntry, documentShortName, entryHref, getChanges, getDocuments } from "@/lib/regulations";

export const metadata: Metadata = {
  title: "What changes in 2027 and 2028 · PitWall",
  description: "Every change to the F1 regulations already approved for later seasons, word by word.",
};
export const dynamic = "force-dynamic";

const count = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;

export default async function ChangesPage() {
  const [changes, documents] = await Promise.all([getChanges(), getDocuments()]);
  const years = [...new Set(changes.map((c) => c.season.year))];
  const without = documents.filter((d) => !changes.some((c) => c.entry.document === d.key));
  return (
    <>
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>What changes next</h1>
      <p className="lede">
        The FIA prints the rules it has approved for later seasons in full, without saying what is
        different. This page compares them with the season before, word by word.
      </p>
      <ul className="year-links">
        {years.map((year) => (
          <li key={year}>
            <a href={`#${year}`}>
              <strong>{year}</strong>
              {count(changes.filter((c) => c.season.year === year).length, "article")}
            </a>
          </li>
        ))}
      </ul>
      {years.map((year) => (
        <section key={year} id={String(year)} className="year" aria-labelledby={`${year}-heading`}>
          <h2 id={`${year}-heading`}>From {year}</h2>
          {changes
            .filter((c) => c.season.year === year)
            .map((change) => (
              <Change key={change.entry.id} change={change} />
            ))}
        </section>
      ))}
      {without.map((d) => (
        <p key={d.key} className="no-changes">
          The {documentShortName(d.key)} Regulations ({d.issue}) print no text for later seasons yet.
        </p>
      ))}
    </>
  );
}

function Change({ change: { entry, chapter, season, text } }: { change: ChangedEntry }) {
  // A text that comes back is the current article's page, opened on the later season.
  const href = entryHref(entry.id) + (season.kind === "restored" ? `?season=${season.year}` : "");
  return (
    <article className="change">
      <header>
        <h3>
          <Link href={href}>
            <span className="article-id">{entry.article_id}</span> {entry.title}
          </Link>
        </h3>
        <p>{chapterName(chapter)}</p>
        <p>
          {season.kind === "new" && <span className="badge future">New</span>}
          {season.kind === "restored" && <span className="badge current">Earlier text returns</span>}
          {season.until === season.year && <span className="badge future">{season.year} only</span>}
        </p>
      </header>
      <EntryText text={text} edits={season.edits} onlyChanged={season.kind !== "new"} />
    </article>
  );
}
