import type { Metadata } from "next";
import Link from "next/link";
import { SearchForm } from "@/components/SearchForm";
import { entryHref, searchRegulations, seasonLabel } from "@/lib/regulations";
import { sectionName } from "@/lib/sections";

export const dynamic = "force-dynamic";

type Props = { searchParams: Promise<{ q?: string | string[] }> };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { q } = await searchParams;
  return {
    title: typeof q === "string" && q ? `“${q}” · Regulations · PitWall` : "Search · PitWall",
    robots: { index: false },
  };
}

export default async function SearchPage({ searchParams }: Props) {
  const { q } = await searchParams;
  const query = typeof q === "string" ? q.trim().slice(0, 200) : "";
  const hits = query.length >= 2 ? await searchRegulations(query) : [];
  return (
    <>
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>Search</h1>
      <SearchForm defaultValue={query} autoFocus={!query} />
      {query.length >= 2 && (
        <p className="result-count" role="status">
          {hits.length === 0 ? `Nothing found for “${query}”.` : `Results for “${query}”`}
        </p>
      )}
      <ol className="results">
        {hits.map(({ entry, snippet, exact }) => (
          <li key={entry.id}>
            <Link href={entryHref(entry.id)}>
              <span className="result-head">
                <span className="article-id">{entry.article_id}</span>
                {entry.title && <span className="result-title">{entry.title}</span>}
                {exact && <span className="badge current">Article number</span>}
                {entry.applies_from && (
                  <span className="badge future">
                    {seasonLabel(entry.applies_from, entry.applies_until)}
                  </span>
                )}
              </span>
              <span className="snippet">{snippet}</span>
              <span className="result-meta">
                {sectionName(entry.document)} · page {entry.page}
              </span>
            </Link>
          </li>
        ))}
      </ol>
      {query.length >= 2 && (
        <p className="ask-about">
          Want an answer rather than articles?{" "}
          <Link href={`/?ask=${encodeURIComponent(query)}`}>Ask PitWall</Link>
        </p>
      )}
    </>
  );
}
