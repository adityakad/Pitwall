import Link from "next/link";
import { documentLabel } from "@/lib/answerText";
import { entryHref } from "@/lib/regulations";
import type { DeletedRule } from "@/lib/types";

/** A rule the FIA has crossed out, shown the way the PDF shows it. It is not a citation: nothing
 * in an answer rests on it. */
export function DeletedRuleCard({ rule }: { rule: DeletedRule }) {
  return (
    <section className="citation deleted-rule" aria-label={`Deleted rule: ${rule.title}`}>
      <div className="citation-head">
        <del className="article-id">Art. {rule.article_id}</del>
        <del className="citation-title">{rule.title}</del>
        <span className="badge gone">Deleted by the FIA</span>
      </div>
      <blockquote className="quote">
        <del>{rule.text}</del>
      </blockquote>
      <div className="citation-meta">
        <span>
          {documentLabel(rule.document)}, {rule.issue}, page {rule.page}
        </span>
        {rule.pdf_url && (
          <a href={`${rule.pdf_url}#page=${rule.page}`} target="_blank" rel="noreferrer">
            See it crossed out in the PDF ↗
          </a>
        )}
        {rule.number_now && (
          <Link href={entryHref(`${rule.document}:${rule.article_id}`)}>
            Read Art. {rule.article_id} as it is now
          </Link>
        )}
      </div>
    </section>
  );
}
