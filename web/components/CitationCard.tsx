import Link from "next/link";
import {
  type CitedArticle,
  type Quote,
  citationAnchor,
  rulebookLabel,
  pagesLabel,
} from "@/lib/answerText";
import { cells } from "@/lib/regulationText";
import { entryHref } from "@/lib/regulations";
import { seasonLabel, when } from "@/lib/season";

/** An answer can be older than the season: what was a change then may be the rule now. */
const BADGES = {
  past: { className: "badge gone", title: "No longer in force" },
  now: { className: "badge current", title: "In force now" },
  later: { className: "badge future", title: "Approved change, not yet in force" },
  returns: { className: "badge future", title: "Not in force now, but approved to return" },
};

export function CitationCard({
  article,
  messageId,
  hovered,
  onHover,
  checked = true,
}: {
  article: CitedArticle;
  messageId: string;
  hovered: boolean; // pointed at on the map
  onHover: (entryId: string | null) => void;
  checked?: boolean;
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
          <span {...BADGES[article.again_from ? "returns" : when(article.applies_from, article.applies_until)]}>
            {article.again_from
              ? `${article.applies_from}, and again from ${article.again_from}`
              : seasonLabel(article.applies_from, article.applies_until)}
          </span>
        )}
      </div>
      {article.quotes.map((quote) =>
        quote.heading ? (
          <TableRow key={quote.text} quote={quote} heading={quote.heading} />
        ) : (
          <blockquote key={quote.text} className="quote">
            <span>{quote.text}</span>
          </blockquote>
        ),
      )}
      <div className="citation-meta">
        {checked && <span className="verified">Checked word for word</span>}
        <span>
          {rulebookLabel(article)}, {pagesLabel(article.quotes)}
        </span>
        {article.same_in && !article.applies_from && <span>The same in {article.same_in}</span>}
        <Link href={entryHref(article.entry_id, article.quotes[0].text)}>Read the full article</Link>
      </div>
    </li>
  );
}

/** A quoted table row, each value under the name of its column. Cells whose column has no name
 * say what the row is about. */
function TableRow({ quote, heading }: { quote: Quote; heading: string[] }) {
  const row = cells(quote.text).map((value, i) => ({ name: heading[i] ?? "", value }));
  const title = row.filter((cell) => !cell.name && cell.value).map((cell) => cell.value);
  return (
    <blockquote className="quote-row">
      {title.length > 0 && <strong>{title.join(", ")}</strong>}
      <dl>
        {row
          .filter((cell) => cell.name && cell.value)
          .map((cell, i) => (
            <div key={i}>
              <dt>{cell.name}</dt>
              <dd>{cell.value}</dd>
            </div>
          ))}
      </dl>
    </blockquote>
  );
}
