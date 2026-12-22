import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { SearchForm } from "@/components/SearchForm";
import { documentShortName, entryHref, getContents, listTitle, seasonLabel } from "@/lib/regulations";

export const dynamic = "force-dynamic";

type Props = { params: Promise<{ document: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { document } = await params;
  return { title: `${documentShortName(document)} Regulations · PitWall` };
}

export default async function ContentsPage({ params }: Props) {
  const { document } = await params;
  const contents = await getContents(document);
  if (!contents) notFound();
  const { document: doc, chapters } = contents;
  return (
    <>
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>{documentShortName(doc.key)} Regulations</h1>
      <p className="lede">
        {doc.title}, {doc.issue}.{" "}
        {doc.pdf_url && (
          <a href={doc.pdf_url} target="_blank" rel="noreferrer">
            Official PDF ↗
          </a>
        )}
      </p>
      <SearchForm />
      <div className="contents">
        {chapters.map((chapter) => (
          <details key={chapter.heading} className="chapter">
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
                            {seasonLabel(entry.applies_from, entry.applies_until)}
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
