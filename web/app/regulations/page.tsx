import type { Metadata } from "next";
import Link from "next/link";
import { SearchForm } from "@/components/SearchForm";
import { documentShortName, getDocuments } from "@/lib/regulations";

export const metadata: Metadata = { title: "Regulations · PitWall" };
// Rendered per request (the API may be unreachable at build time); the data itself is cached.
export const dynamic = "force-dynamic";

export default async function RegulationsHome() {
  const documents = await getDocuments();
  const seasons = [...new Set(documents.flatMap((d) => [d, ...(d.later ?? [])].map((r) => r.season ?? 2026)))].sort();
  return (
    <>
      <h1>F1 Regulations</h1>
      <p className="lede">
        The full text PitWall answers from, one page per article, for {seasons.join(" and ")}. Search
        by topic or jump to an article number.
      </p>
      <SearchForm />
      <Link href="/regulations/changes" className="changes-link">
        <strong>What changes in 2027 and 2028</strong>
        <span>Every rule compared with the season before, word by word</span>
      </Link>
      <ul className="documents">
        {documents.map((doc) => (
          <li key={doc.key} className="document-card">
            <h2>{documentShortName(doc.key)} Regulations</h2>
            <ul>
              {[doc, ...(doc.later ?? [])].map((book, i) => (
                <li key={book.issue + book.title} className={i ? "later" : undefined}>
                  <Link href={`/regulations/${doc.key}${i ? `?season=${book.season}` : ""}`}>
                    <strong>{book.season ?? book.title.slice(0, 4)}</strong>
                    <span>
                      {book.issue}
                      <small>{book.entries.toLocaleString("en")} articles and definitions</small>
                    </span>
                  </Link>
                  {book.pdf_url && (
                    <a className="pdf-link" href={book.pdf_url} target="_blank" rel="noreferrer">
                      Official PDF ↗
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </>
  );
}
