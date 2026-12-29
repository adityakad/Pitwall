"use client";

import {
  REFUSAL_LABELS,
  citationAnchor,
  formatDay,
  formatSeconds,
  groupCitations,
  points,
  referencedCard,
  segments,
} from "@/lib/answerText";
import type { Verdict } from "@/lib/api";
import { shareHref } from "@/lib/shared";
import type { AskResponse } from "@/lib/types";
import { DeletedRuleCard } from "./DeletedRuleCard";
import { CitationCard } from "./CitationCard";
import { HowAnswered } from "./HowAnswered";
import { Rating } from "./Rating";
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
  verdict,
  onVerdict,
  onAskAgain,
}: {
  response: AskResponse;
  messageId: string;
  fresh?: boolean; // just arrived: lights out, and the quotes are ticked off
  hovered?: string | null; // entry id pointed at on the map
  onHover?: (entryId: string | null) => void;
  outdated?: boolean; // shared before the regulations were updated: the quotes may be gone
  verdict?: Verdict;
  onVerdict?: (verdict: Verdict) => void; // left out: no "Was this right?"
  onAskAgain?: () => void; // for an answer that was written for another wording
}) {
  const articles = groupCitations(response.citations);
  const { lead, rest } = points(response.answer);

  /** A text whose article numbers lead to their quotes below. */
  const linked = (text: string) =>
    segments(text).map((seg, i) => {
      const card = seg.kind === "article" && referencedCard(articles, seg.articleId, seg.year);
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
    });

  const meta = [
    response.prepared_on
      ? `prepared on ${formatDay(response.prepared_on)}`
      : response.cached
        ? "cached answer"
        : formatSeconds(response.latency_ms),
    response.usage?.model,
  ].filter(Boolean);

  return (
    <div className={["answer", response.refused && "refused", fresh && "fresh"].filter(Boolean).join(" ")}>
      {fresh && <StartLights lit={5} out />}
      {response.standalone_question && (
        <p className="interpreted">
          Read as: <span>{response.standalone_question}</span>
        </p>
      )}
      {response.same_as && (
        <p className="interpreted">
          Already answered as: <span>{response.same_as}</span>{" "}
          {onAskAgain && (
            <button type="button" onClick={onAskAgain}>
              Answer mine instead
            </button>
          )}
        </p>
      )}
      {response.refused && (
        <p className="refusal-label">
          {REFUSAL_LABELS[response.refusal_reason ?? ""] ?? "No answer"}
        </p>
      )}
      <div className="answer-body">
        <p className="answer-text">{linked(lead)}</p>
        {rest.length > 0 && (
          <ul className="answer-points">
            {rest.map((point, i) => (
              <li key={i}>{linked(point)}</li>
            ))}
          </ul>
        )}
      </div>
      {articles.length > 0 && (
        <ul className="citations" aria-label="Cited articles">
          {articles.map((article) => (
            <CitationCard
              key={article.entry_id}
              article={article}
              id={citationAnchor(messageId, article.article_id, article.applies_from)}
              hovered={hovered === article.entry_id}
              onHover={onHover}
              checked={!outdated}
            />
          ))}
        </ul>
      )}
      {response.deleted && <DeletedRuleCard rule={response.deleted} />}
      {(meta.length > 0 || response.share) && (
        <div className="meta">
          {response.share && (
            <ShareButton href={shareHref(response.share)} title={response.standalone_question ?? response.question} />
          )}
          <span>{meta.join(" · ")}</span>
        </div>
      )}
      {onVerdict && response.share && (
        <Rating share={response.share} refused={response.refused} verdict={verdict} onVerdict={onVerdict} />
      )}
      <HowAnswered response={response} onHover={onHover} />
    </div>
  );
}
