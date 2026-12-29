import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { SearchForm } from "@/components/SearchForm";
import {
  type EntrySummary,
  type Season,
  entryHref,
  getChanges,
  getContents,
  listTitle,
  sectionHref,
} from "@/lib/regulations";
import { chapterSlug } from "@/lib/rulebook";
import { SEASON, when } from "@/lib/season";
import { sectionName, sectionOf } from "@/lib/sections";

export const dynamic = "force-dynamic";

type Props = {
  params: Promise<{ document: string }>;
  searchParams: Promise<{ season?: string | string[]; chapter?: string | string[] }>;
};

/** "ARTICLE C3: AERODYNAMIC COMPONENTS" -> "c3" */
const slugOf = (heading: string) => chapterSlug(heading.split(":")[0].replace(/^article\s+/i, ""));

const KINDS: Partial<Record<Season["kind"], string>> = { amended: "Reworded", new: "New", moved: "Renumbered" };

export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const { document } = await params;
  const { season } = await searchParams;
  const year = typeof season === "string" && /^20\d\d$/.test(season) ? Number(season) : SEASON;
  return {
    title: `${year} F1 ${sectionName(document)} · PitWall`,
    description: `Every article of the ${year} FIA Formula 1 ${sectionName(document)}. ${sectionOf(document)?.about ?? ""}`.trim(),
    alternates: { canonical: sectionHref(document, year) },
  };
}

export default async function ContentsPage({ params, searchParams }: Props) {
  const { document } = await params;
  const { season, chapter: wanted } = await searchParams;
  const contents = await getContents(document, typeof season === "string" ? season : undefined);
  if (!contents) notFound();
  const { document: doc, chapters } = contents;
  const books = [...(doc.earlier ?? []), doc, ...(doc.later ?? [])];
  const book = books.find((b) => b.season === contents.season) ?? doc;
  // what is different about each rule from the season before, where its rulebook is here too
  const [first] = books;
  const kinds = new Map(
    book === first ? [] : (await getChanges()).flatMap((c) => (c.season.year === book.season ? [[c.entry.id, c.season.kind] as const] : [])),
  );
  return (
    <>
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>{sectionName(doc.key)}</h1>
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
              href={sectionHref(doc.key, b.season)}
              className={b === doc ? "current" : undefined}
              aria-current={b === book ? "page" : undefined}
              scroll={false}
            >
              <strong>{b.season}</strong>
              <span>{b === doc ? "in force" : b.issue}</span>
            </Link>
          ))}
          {book !== first && <Link href={`/regulations/changes?in=${doc.key}`}>{when(book.season) === "later" ? "What changes" : "What changed"}</Link>}
        </nav>
      )}
      <div className="contents">
        {chapters.map((chapter) => (
          <details
            key={`${contents.season}:${chapter.heading}`}
            id={slugOf(chapter.heading)}
            open={slugOf(chapter.heading) === wanted}
            className="chapter"
          >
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
                        <Different entry={entry} kind={kinds.get(entry.id)} book={book.season} />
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

/** What sets a rule apart from the season before, or, in a rulebook that is over, from the rules now. */
function Different({ entry, kind, book }: { entry: EntrySummary; kind?: Season["kind"]; book: number }) {
  if (kind) return KINDS[kind] ? <span className="badge future">{KINDS[kind]}</span> : null;
  return when(book, book) === "past" && entry.applies_from ? <span className="badge gone">Until {entry.applies_until}</span> : null;
}
