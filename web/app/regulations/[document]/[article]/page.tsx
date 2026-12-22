import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { EntryText } from "@/components/EntryText";
import {
  documentShortName,
  entryHref,
  entryIdFrom,
  entryLabel,
  getEntry,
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
            <span className="badge future">Approved change, applies from {entry.applies_from}</span>
          ) : (
            !isDefinition && <span className="badge current">Current rule</span>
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

      {entry.versions.length > 0 && (
        <aside className="versions">
          {entry.versions.map((v) => (
            <Link key={v.id} href={entryHref(v.id)}>
              {v.applies_from
                ? `This article changes from ${v.applies_from}: see the approved text →`
                : "See the rule currently in force →"}
            </Link>
          ))}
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
