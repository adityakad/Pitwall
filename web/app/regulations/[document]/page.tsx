import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { SearchForm } from "@/components/SearchForm";
import {
  type Season,
  documentShortName,
  entryHref,
  getChanges,
  getContents,
  listTitle,
  seasonLabel,
} from "@/lib/regulations";

export const dynamic = "force-dynamic";

type Props = {
  params: Promise<{ document: string }>;
  searchParams: Promise<{ season?: string | string[] }>;
};

const KINDS: Partial<Record<Season["kind"], string>> = { amended: "Reworded", new: "New", moved: "Renumbered" };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { document } = await params;
  return { title: `${documentShortName(document)} Regulations · PitWall` };
}

export default async function ContentsPage({ params, searchParams }: Props) {
  const { document } = await params;
  const { season } = await searchParams;
  const contents = await getContents(document, typeof season === "string" ? season : undefined);
  if (!contents) notFound();
  const { document: doc, chapters } = contents;
  const books = [doc, ...(doc.later ?? [])];
  const book = books.find((b) => b.season === contents.season) ?? doc;
  // what is different about each rule of a later season
  const kinds = new Map(
    book === doc ? [] : (await getChanges()).map((c) => [c.entry.id, c.season.kind] as const),
  );
  return (
    <>
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>{documentShortName(doc.key)} Regulations</h1>
      <p className="lede">
        {book.title}, {book.issue}.{" "}
        {book.pdf_url && (
          <a href={book.pdf_url} target="_blank" rel="noreferrer">
            Official PDF ↗
          </a>
        )}
      </p>
      <SearchForm />
      {books.length > 1 && (
        <nav className="season-links" aria-label="Season">
          {books.map((b) => (
            <Link
              key={b.season}
              href={`/regulations/${doc.key}${b === doc ? "" : `?season=${b.season}`}`}
              className={b === doc ? "current" : undefined}
              aria-current={b === book ? "page" : undefined}
              scroll={false}
            >
              <strong>{b.season}</strong>
              <span>{b === doc ? "in force" : b.issue}</span>
            </Link>
          ))}
          {book !== doc && <Link href={`/regulations/changes?in=${doc.key}`}>What changes</Link>}
        </nav>
      )}
      <div className="contents">
        {chapters.map((chapter) => (
          <details key={`${contents.season}:${chapter.heading}`} className="chapter">
            <summary>
              {chapter.heading}
              <span className="count">
                {chapter.sections.reduce((n, s) => n + s.entries.length, 0)}
              </span>
            </summary>
            {chapter.sections.map((section, i) => (
              <section key={section.heading ?? i}>
                {section.heading && <h3>{section.heading}</h3>}
                <ul>
                  {section.entries.map((entry) => (
                    <li key={entry.id}>
                      <Link href={entryHref(entry.id)}>
                        <span className="article-id">
                          {entry.article_id.startsWith("Appendix") ? "" : entry.article_id}
                        </span>
                        <span>{listTitle(entry, section.heading)}</span>
                        {entry.applies_from && (
                          <span className="badge future">
                            {book === doc
                              ? seasonLabel(entry.applies_from, entry.applies_until)
                              : KINDS[kinds.get(entry.id) ?? "amended"]}
                          </span>
                        )}
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </details>
        ))}
      </div>
    </>
  );
}
