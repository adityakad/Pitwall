"use client";

import {
  REFUSAL_LABELS,
  citationAnchor,
  formatCost,
  formatDay,
  formatSeconds,
  groupCitations,
  referencedCard,
  segments,
} from "@/lib/answerText";
import type { AskResponse } from "@/lib/types";
import { CitationCard } from "./CitationCard";
import { ShareButton } from "./ShareButton";
import { StartLights } from "./StartLights";

function jumpTo(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "nearest" });
  el.classList.remove("flash");
  void el.offsetWidth; // restart the highlight animation
  el.classList.add("flash");
  el.focus({ preventScroll: true });
}

export function AnswerView({
  response,
  messageId,
  fresh = false,
  hovered = null,
  onHover = () => {},
  outdated = false,
}: {
  response: AskResponse;
  messageId: string;
  fresh?: boolean; // just arrived: lights out, and the quotes are ticked off
  hovered?: string | null; // entry id pointed at on the map
  onHover?: (entryId: string | null) => void;
  outdated?: boolean; // shared before the regulations were updated: the quotes may be gone
}) {
  const articles = groupCitations(response.citations);

  const cost = formatCost(
    (response.usage?.cost_usd ?? 0) + (response.condense_usage?.cost_usd ?? 0) || null,
  );
  const live = !response.cached && !response.prepared_on;
  const meta = [
    response.prepared_on
      ? `prepared on ${formatDay(response.prepared_on)}`
      : response.cached
        ? "cached answer"
        : formatSeconds(response.latency_ms),
    response.usage?.model,
    live && response.usage
      ? `${response.usage.input_tokens + (response.condense_usage?.input_tokens ?? 0)} in / ${
          response.usage.output_tokens + (response.condense_usage?.output_tokens ?? 0)
        } out tokens`
      : null,
    live ? cost : null,
  ].filter(Boolean);

  return (
    <div className={["answer", response.refused && "refused", fresh && "fresh"].filter(Boolean).join(" ")}>
      {fresh && <StartLights lit={5} out />}
      {response.standalone_question && (
        <p className="interpreted">
          Read as: <span>{response.standalone_question}</span>
        </p>
      )}
      {response.refused && (
        <p className="refusal-label">
          {REFUSAL_LABELS[response.refusal_reason ?? ""] ?? "No answer"}
        </p>
      )}
      <p className="answer-text">
        {segments(response.answer).map((seg, i) => {
          if (seg.kind === "text") return <span key={i}>{seg.text}</span>;
          const card = referencedCard(articles, seg.articleId, seg.year);
          if (!card) return <span key={i}>{seg.text}</span>;
          const id = citationAnchor(messageId, card.article_id, card.applies_from);
          return (
            <a
              key={i}
              href={`#${id}`}
              className="ref"
              onClick={(e) => {
                e.preventDefault();
                jumpTo(id);
              }}
            >
              {seg.text}
            </a>
          );
        })}
      </p>
      {articles.length > 0 && (
        <ul className="citations" aria-label="Cited articles">
          {articles.map((article) => (
            <CitationCard
              key={article.entry_id}
              article={article}
              messageId={messageId}
              hovered={hovered === article.entry_id}
              onHover={onHover}
              checked={!outdated}
            />
          ))}
        </ul>
      )}
      {(meta.length > 0 || response.share) && (
        <div className="meta">
          {response.share && (
            <ShareButton token={response.share} question={response.standalone_question ?? response.question} />
          )}
          <span>{meta.join(" · ")}</span>
        </div>
      )}
    </div>
  );
}
