import { highlight, reflow } from "@/lib/regulationText";
import { ScrollToMark } from "./ScrollToMark";

/** Regulation text as paragraphs, with an optional quote highlighted (from a citation link). */
export function EntryText({ text, quote }: { text: string; quote?: string }) {
  const paragraphs = highlight(reflow(text), quote);
  let first = true;
  const found = paragraphs.some((p) => p.some((piece) => piece.marked));
  return (
    <div className="entry-text">
      {quote && !found && (
        <p className="quote-missing">The quoted passage couldn&apos;t be located in this text.</p>
      )}
      {paragraphs.map((pieces, i) => (
        <p key={i}>
          {pieces.map((piece, j) => {
            if (!piece.marked) return <span key={j}>{piece.text}</span>;
            const id = first ? "quote" : undefined;
            first = false;
            return (
              <mark key={j} id={id}>
                {piece.text}
              </mark>
            );
          })}
        </p>
      ))}
      {found && <ScrollToMark />}
    </div>
  );
}
