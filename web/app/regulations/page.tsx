import type { Metadata } from "next";
import Link from "next/link";
import { SearchForm } from "@/components/SearchForm";
import { documentShortName, getDocuments } from "@/lib/regulations";

export const metadata: Metadata = { title: "Regulations · PitWall" };
// Rendered per request (the API may be unreachable at build time); the data itself is cached.
export const dynamic = "force-dynamic";

export default async function RegulationsHome() {
  const documents = await getDocuments();
  return (
    <>
      <h1>2026 F1 Regulations</h1>
      <p className="lede">
        The full text PitWall answers from, one page per article. Search by topic or jump to an
        article number.
      </p>
      <SearchForm />
      <Link href="/regulations/changes" className="changes-link">
        <strong>What changes in 2027 and 2028</strong>
        <span>Every change already approved, word by word</span>
      </Link>
      <ul className="documents">
        {documents.map((doc) => (
          <li key={doc.key}>
            <Link href={`/regulations/${doc.key}`} className="document-card">
              <span className="document-name">{documentShortName(doc.key)} Regulations</span>
              <span className="document-title">{doc.title}</span>
              <span className="document-meta">
                {doc.issue} · {doc.entries} articles and definitions
              </span>
            </Link>
            {doc.pdf_url && (
              <a className="pdf-link" href={doc.pdf_url} target="_blank" rel="noreferrer">
                Official PDF ↗
              </a>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
