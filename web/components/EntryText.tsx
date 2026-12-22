import { type Table, blocks, highlight, isQuotedRow, reflow } from "@/lib/regulationText";
import { ScrollToMark } from "./ScrollToMark";

/** Regulation text as paragraphs and tables, with an optional quote highlighted (from a citation
 * link). */
export function EntryText({ text, quote }: { text: string; quote?: string }) {
  const parts = blocks(text);
  // One highlight over all the running text: a quote can cross paragraphs.
  const prose = parts.map((part) => (part.kind === "text" ? reflow(part.text) : []));
  const marked = highlight(prose.flat(), quote);
  const inProse = marked.some((p) => p.some((piece) => piece.marked));
  const inTable = parts.some(
    (part) => part.kind === "table" && part.table.rows.some((row) => isQuotedRow(row, quote)),
  );
  let paragraph = 0;
  let first = true;
  const anchor = () => {
    const id = first ? "quote" : undefined;
    first = false;
    return id;
  };

  return (
    <div className="entry-text">
      {quote && !inProse && !inTable && (
        <p className="quote-missing">The quoted passage couldn&apos;t be located in this text.</p>
      )}
      {parts.map((part, i) => {
        if (part.kind === "table") {
          return <RuleTable key={i} table={part.table} quote={quote} anchor={anchor} />;
        }
        return prose[i].map((_, j) => (
          <p key={`${i}-${j}`}>
            {marked[paragraph++].map((piece, k) =>
              piece.marked ? (
                <mark key={k} id={anchor()}>
                  {piece.text}
                </mark>
              ) : (
                <span key={k}>{piece.text}</span>
              ),
            )}
          </p>
        ));
      })}
      {(inProse || inTable) && <ScrollToMark />}
    </div>
  );
}

function RuleTable({
  table,
  quote,
  anchor,
}: {
  table: Table;
  quote?: string;
  anchor: () => string | undefined;
}) {
  return (
    // Wide tables scroll sideways, so they must be reachable by keyboard.
    <div className="rule-table" role="region" aria-label="Table" tabIndex={0}>
      <table>
        {table.heading.length > 0 && (
          <thead>
            <tr>
              {table.heading.map((name, i) => (
                <th key={i} scope="col">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {table.rows.map((row, i) => {
            const quoted = isQuotedRow(row, quote);
            return (
              <tr key={i} className={quoted ? "quoted" : undefined} id={quoted ? anchor() : undefined}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
