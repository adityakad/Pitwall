import Link from "next/link";
import { Fragment } from "react";
import {
  type Annotations,
  type Piece,
  type Table,
  annotate,
  blocks,
  isQuotedRow,
  referencePieces,
  reflow,
} from "@/lib/regulationText";
import { type Edit, type Term, entryHref } from "@/lib/regulations";
import { ScrollToMark } from "./ScrollToMark";
import { TermCards } from "./TermCards";

export interface EntryTextProps {
  text: string;
  quote?: string; // marked, from a citation link
  edits?: Edit[]; // what changed since the season before
  terms?: Term[];
  references?: Record<string, string>; // article id -> entry id
  onlyChanged?: boolean; // leave out the paragraphs that stay the same
}

/** Regulation text as paragraphs and tables, with what a reader may want to see in it. */
export function EntryText({ text, quote, edits = [], terms = [], references = {}, onlyChanged }: EntryTextProps) {
  const links = Object.fromEntries(Object.entries(references).map(([id, entry]) => [id, entryHref(entry)]));
  const notes: Annotations = { quote, edits, terms, references: links };
  const parts = blocks(text).map((part) =>
    part.kind === "text"
      ? { ...part, paragraphs: annotate(reflow(part.text), notes, part.start) }
      : { ...part, quoted: part.table.rows.map((row) => isQuotedRow(row, quote)) },
  );
  const found = parts.some((part) =>
    part.kind === "text" ? part.paragraphs.flat().some((p) => p.quoted) : part.quoted.includes(true),
  );
  let first = true;
  const anchor = () => {
    const id = first ? "quote" : undefined;
    first = false;
    return id;
  };

  return (
    <TermCards terms={terms}>
      {quote && !found && (
        <p className="quote-missing">The quoted passage couldn&apos;t be located in this text.</p>
      )}
      {parts.map((part, i) => {
        if (part.kind === "table") {
          return <RuleTable key={i} table={part.table} quoted={part.quoted} edits={edits} links={links} anchor={anchor} onlyChanged={onlyChanged} />;
        }
        return part.paragraphs
          .filter((pieces) => !onlyChanged || pieces.some((p) => p.added || p.removed))
          .map((pieces, j) => <p key={`${i}-${j}`}>{render(pieces, terms, anchor)}</p>);
      })}
      {found && <ScrollToMark />}
    </TermCards>
  );
}

/** Pieces side by side that are all quoted, or all new, are one mark. */
function render(pieces: Piece[], terms: Term[], anchor: () => string | undefined) {
  const runs: Piece[][] = [];
  for (const piece of pieces) {
    const run = runs.at(-1);
    const { quoted, added, removed } = run?.[0] ?? {};
    if (run && quoted === piece.quoted && added === piece.added && removed === piece.removed) run.push(piece);
    else runs.push([piece]);
  }
  return runs.map((run, i) => {
    let out: React.ReactNode = run.map((piece, j) => <Words key={j} piece={piece} terms={terms} />);
    if (run[0].quoted) out = <mark id={anchor()}>{out}</mark>;
    if (run[0].added) out = <ins>{out}</ins>;
    if (run[0].removed) out = <del>{out}</del>;
    return <Fragment key={i}>{out}</Fragment>;
  });
}

function Words({ piece: { text, href, term }, terms }: { piece: Piece; terms: Term[] }) {
  if (href) return <Link href={href}>{text}</Link>;
  if (term === undefined) return text;
  // Works as a link without JavaScript; TermCards shows the definition in place.
  return (
    <Link href={entryHref(terms[term].entry_id)} className="term" data-term={term} prefetch={false}>
      {text}
    </Link>
  );
}

function RuleTable({
  table,
  quoted,
  edits,
  links,
  anchor,
  onlyChanged,
}: {
  table: Table;
  quoted: boolean[];
  edits: Edit[];
  links: Record<string, string>;
  anchor: () => string | undefined;
  onlyChanged?: boolean;
}) {
  const changed = table.rowEnds.map((end, i) =>
    edits.some(({ at, added }) => at < end && at + added > (table.rowEnds[i - 1] ?? end)),
  );
  if (onlyChanged && !changed.includes(true)) return null;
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
          {table.rows.map((row, i) => (
            <tr
              key={i}
              className={[quoted[i] && "quoted", changed[i] && "added"].filter(Boolean).join(" ") || undefined}
              id={quoted[i] ? anchor() : undefined}
            >
              {row.map((cell, j) => (
                <td key={j}>
                  {referencePieces(cell, links).map(({ text, href }, k) =>
                    href ? (
                      <Link key={k} href={href} prefetch={false}>
                        {text}
                      </Link>
                    ) : (
                      text
                    ),
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
