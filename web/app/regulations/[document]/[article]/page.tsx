import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { EntryText } from "@/components/EntryText";
import {
  describeChange,
  documentShortName,
  entryHref,
  entryIdFrom,
  entryLabel,
  getEntry,
  seasonLabel,
} from "@/lib/regulations";

export const dynamic = "force-dynamic";

type Props = {
  params: Promise<{ document: string; article: string }>;
  searchParams: Promise<{ quote?: string | string[] }>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { document, article } = await params;
  const entry = await getEntry(entryIdFrom(document, article));
  if (!entry) return { title: "Not found · PitWall" };
  return {
    title: `${entryLabel(entry)}${entry.applies_from ? ` (from ${entry.applies_from})` : ""} · PitWall`,
    description: entry.text.slice(0, 200),
  };
}

export default async function EntryPage({ params, searchParams }: Props) {
  const { document, article } = await params;
  const { quote } = await searchParams;
  const entry = await getEntry(entryIdFrom(document, article));
  if (!entry) notFound();

  const isDefinition = entry.id.split(":").length > 2;
  const heading = entry.article_id.startsWith("Appendix")
    ? `${entry.article_id}${entry.title ? `: ${entry.title}` : ""}`
    : `Art. ${entry.article_id}`;
  const pages = entry.page === entry.page_end ? `page ${entry.page}` : `pages ${entry.page}–${entry.page_end}`;
  const ask = `Explain ${entry.article_id.startsWith("Appendix") ? entry.title ?? entry.article_id : `Art. ${entry.article_id}`}${entry.applies_from ? ` (from ${entry.applies_from})` : ""} of the ${documentShortName(entry.document)} Regulations.`;

  return (
    <article className="entry">
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
        <Link href={`/regulations/${entry.document}`}>{documentShortName(entry.document)}</Link>
        {entry.heading_path.map((h) => (
          <span key={h}>{h}</span>
        ))}
      </nav>

      <header className="entry-head">
        <h1>
          {heading}
          {!entry.article_id.startsWith("Appendix") && entry.title && <span> {entry.title}</span>}
        </h1>
        <p className="entry-meta">
          {entry.applies_from ? (
            <span className="badge future">
              Approved change: {seasonLabel(entry.applies_from, entry.applies_until).toLowerCase()}
            </span>
          ) : (
            (!isDefinition || entry.applies_until) && (
              <span className="badge current">
                Current rule{entry.applies_until ? `, until the end of ${entry.applies_until}` : ""}
              </span>
            )
          )}
          <span>
            {entry.document_title}, {entry.issue}, {pages}
          </span>
          {entry.pdf_url && (
            <a href={entry.pdf_url} target="_blank" rel="noreferrer">
              Open in the official PDF ↗
            </a>
          )}
        </p>
      </header>

      {(entry.applies_from || entry.versions.length > 0) && (
        <aside className="versions" aria-label="Changes to this article">
          {entry.same_as && (
            <p>
              Word for word the same as <Link href={entryHref(entry.same_as)}>the earlier rule</Link>,
              which applies again.
            </p>
          )}
          {entry.changes?.map((change) =>
            change.entry_id === entry.id || entry.same_as === change.entry_id ? (
              <p key={change.year}>{describeChange(change)}</p>
            ) : (
              <p key={change.year}>
                <Link href={entryHref(change.entry_id)}>{describeChange(change)}</Link>
              </p>
            ),
          )}
          {entry.applies_from && entry.versions.some((v) => v.applies_from === null) && (
            <p>
              <Link href={entryHref(entry.versions.find((v) => v.applies_from === null)!.id)}>
                See the rule currently in force →
              </Link>
            </p>
          )}
        </aside>
      )}

      <EntryText text={entry.text} quote={typeof quote === "string" ? quote : undefined} />

      <p className="ask-about">
        <Link href={`/?ask=${encodeURIComponent(ask)}`}>Ask PitWall about this article</Link>
      </p>

      <nav className="prev-next" aria-label="Neighbouring articles">
        {entry.previous ? (
          <Link href={entryHref(entry.previous.id)} rel="prev">
            ← {entryLabel(entry.previous)}
          </Link>
        ) : (
          <span />
        )}
        {entry.next && (
          <Link href={entryHref(entry.next.id)} rel="next">
            {entryLabel(entry.next)} →
          </Link>
        )}
      </nav>
    </article>
  );
}
