import Link from "next/link";
import { citationAnchor, documentLabel } from "@/lib/answerText";
import { entryHref } from "@/lib/regulations";
import type { Citation } from "@/lib/types";

export function CitationCard({
  citation,
  messageId,
  anchor,
}: {
  citation: Citation;
  messageId: string;
  anchor: boolean; // the first card for this article carries the id that references jump to
}) {
  const id = anchor
    ? citationAnchor(messageId, citation.article_id, citation.applies_from)
    : undefined;
  return (
    <li className="citation" id={id} tabIndex={-1}>
      <div className="citation-head">
        <span className="article-id">Art. {citation.article_id}</span>
        {citation.title && <span className="citation-title">{citation.title}</span>}
        {citation.applies_from && (
          <span className="badge future" title="Approved change, not yet in force">
            From {citation.applies_from}
          </span>
        )}
      </div>
      <blockquote className="quote">{citation.quote}</blockquote>
      <div className="citation-meta">
        {documentLabel(citation.document)} · page {citation.page} ·{" "}
        <Link href={entryHref(citation.entry_id, citation.quote)}>Read the full article</Link>
      </div>
    </li>
  );
}
