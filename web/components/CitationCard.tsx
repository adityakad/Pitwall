import Link from "next/link";
import { type CitedArticle, citationAnchor, documentLabel, pagesLabel } from "@/lib/answerText";
import { entryHref } from "@/lib/regulations";

export function CitationCard({
  article,
  messageId,
  hovered,
  onHover,
}: {
  article: CitedArticle;
  messageId: string;
  hovered: boolean; // pointed at on the map
  onHover: (entryId: string | null) => void;
}) {
  return (
    <li
      className={hovered ? "citation hovered" : "citation"}
      id={citationAnchor(messageId, article.article_id, article.applies_from)}
      tabIndex={-1}
      onPointerEnter={() => onHover(article.entry_id)}
      onPointerLeave={() => onHover(null)}
    >
      <div className="citation-head">
        <span className="article-id">Art. {article.article_id}</span>
        {article.title && <span className="citation-title">{article.title}</span>}
        {article.applies_from && (
          <span className="badge future" title="Approved change, not yet in force">
            From {article.applies_from}
          </span>
        )}
      </div>
      {article.quotes.map(({ text }) => (
        <blockquote key={text} className="quote">
          <span>{text}</span>
        </blockquote>
      ))}
      <div className="citation-meta">
        <span className="verified">Checked word for word</span>
        <span>
          {documentLabel(article.document)}, {pagesLabel(article.quotes)}
        </span>
        <Link href={entryHref(article.entry_id, article.quotes[0].text)}>Read the full article</Link>
      </div>
    </li>
  );
}
