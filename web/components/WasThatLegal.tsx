"use client";

import Link from "next/link";
import { type FormEvent, type MouseEvent, useCallback, useEffect, useRef, useState } from "react";
import { formatDay } from "@/lib/answerText";
import { ApiError, checkHealth, streamVerdict } from "@/lib/api";
import { newId } from "@/lib/conversations";
import {
  EXAMPLES,
  IDLE,
  INVESTIGATED,
  type Kept,
  MAX_CHARS,
  MIN_CHARS,
  NOTED,
  NO_SIGNAL,
  PATH,
  TITLES,
  boardOf,
  dictated,
  keep,
  keptRulings,
  spokenRuling,
  withFact,
} from "@/lib/legal/ruling";
import type { SharedRuling } from "@/lib/legal/types";
import type { Passage, Stage } from "@/lib/types";
import { LightPanel } from "./LightPanel";
import { Rating } from "./Rating";
import { ShareButton } from "./ShareButton";
import { Row, VerdictSheet } from "./VerdictSheet";

interface Working {
  incident: string;
  stage: Stage | null;
  passages: Passage[];
  noted: boolean; // "noted" stands on the panel for a moment before the investigation begins
  slow: boolean; // nothing heard yet: the free server is starting
}

const STAGES: Record<Stage, string> = {
  condensing: "Reading it",
  retrieving: "Searching the rules",
  generating: "Judging it by these rules",
  searching_again: "Searching again", // only when a question is answered
  verifying: "Checking every quote",
};

/** Describe what happened; the panel beside the track says whether it was legal, and the sheet
 * below it why. `opened`: a ruling that a link brought. */
export function WasThatLegal({ opened }: { opened?: SharedRuling }) {
  const [text, setText] = useState("");
  const [working, setWorking] = useState<Working | null>(null);
  const [shown, setShown] = useState<Kept | null>(opened ? { id: "", ruling: opened.verdict } : null);
  const [problem, setProblem] = useState<string | null>(null);
  const [recorded, setRecorded] = useState(false); // the API keeps what is asked, to find gaps
  const top = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const calling = useRef<AbortController>(undefined);

  useEffect(() => {
    // back from an article: the ruling is in this tab's storage, its name in the address
    const id = new URLSearchParams(window.location.search).get("v");
    const known = id && keptRulings().find((k) => k.id === id);
    if (known) setShown(known);
    void checkHealth().then((up) => setRecorded(!!up?.records_questions));
    return () => calling.current?.abort();
  }, []);

  const judge = useCallback(async (incident: string) => {
    const controller = new AbortController();
    calling.current?.abort();
    calling.current = controller;
    setProblem(null);
    setShown(null);
    setText(incident);
    setWorking({ incident, stage: null, passages: [], noted: true, slow: false });
    const patch = (change: Partial<Working>) => {
      if (!controller.signal.aborted) setWorking((w) => w && { ...w, ...change });
    };
    const timers = [setTimeout(patch, 900, { noted: false }), setTimeout(patch, 6000, { slow: true })];
    top.current?.focus({ preventScroll: true });
    top.current?.scrollIntoView({ block: "start" });
    try {
      const ruling = await streamVerdict(
        incident,
        (event) => {
          clearTimeout(timers[1]);
          if (event.event === "stage") patch({ stage: event.data.stage, slow: false });
          if (event.event === "sources") patch({ passages: event.data.passages });
        },
        controller.signal,
      );
      const one = { id: newId(), ruling };
      keep(one);
      setShown(one);
      window.history.replaceState(null, "", `${PATH}?v=${one.id}`);
    } catch (err) {
      if (controller.signal.aborted) return;
      setProblem(err instanceof ApiError ? err.message : "Something went wrong. Please retry.");
    } finally {
      timers.forEach(clearTimeout);
      if (calling.current === controller) setWorking(null);
    }
  }, []);

  function write(draft: string) {
    setText(draft);
    setShown(null);
    window.history.replaceState(null, "", PATH);
    requestAnimationFrame(() => {
      top.current?.scrollIntoView({ block: "start" });
      field.current?.focus({ preventScroll: true });
    });
  }

  function onFact(fact: string) {
    if (!shown) return;
    const told = withFact(shown.ruling.incident, fact);
    if (told) void judge(told);
    else write(`${shown.ruling.incident} ${fact}`.slice(0, MAX_CHARS)); // too long: shorten it by hand
  }

  /** The router is still on the page of the link that was opened, and wouldn't go there again. */
  function reopen(event: MouseEvent, slug: string) {
    if (opened?.verdict.share !== slug || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    setShown({ id: "", ruling: opened.verdict });
    setProblem(null);
    window.history.replaceState(null, "", `${PATH}/${slug}`);
    top.current?.scrollIntoView({ block: "start" });
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    const incident = text.replace(/\s+/g, " ").trim();
    if (incident.length >= MIN_CHARS) void judge(incident);
  }

  const board = shown
    ? boardOf(shown.ruling)
    : working
      ? working.noted ? NOTED : INVESTIGATED
      : problem
        ? NO_SIGNAL
        : text.trim() ? dictated(text) : IDLE;
  const fromLink = opened && shown?.ruling === opened.verdict;

  return (
    <div className="page-main legal">
      <div className="legal-top" ref={top} tabIndex={-1}>
        <h1>Was that legal?</h1>
        {!shown && !working && (
          <p className="lede">
            Describe something that happened in Formula 1. PitWall finds the rule, says whether it was allowed and what it
            costs, in the rulebook&apos;s own words.
          </p>
        )}
      </div>
      <LightPanel board={board} busy={!!working} />

      {/* read out by a screen reader; the rest is there to browse */}
      <p className="visually-hidden" role="status">
        {shown && !fromLink ? spokenRuling(shown.ruling) : working ? (working.stage ? STAGES[working.stage] : "Noted") : ""}
      </p>

      {shown ? (
        <div className="case">
          <Row title="What happened">
            <p className="incident">{shown.ruling.incident}</p>
            {fromLink && (
              <p className="cost-source">
                Judged by PitWall on <time dateTime={opened.judged_on}>{formatDay(opened.judged_on)}</time>, by the rules of{" "}
                {shown.ruling.season}.
                {opened.outdated && " The regulations have been updated since: some quotes below are no longer in them."}
              </p>
            )}
          </Row>
          <VerdictSheet ruling={shown.ruling} outdated={fromLink ? opened.outdated : false} onFact={onFact}>
            <div className="case-actions">
              <button type="button" className="cta" onClick={() => write("")}>
                Judge something else
              </button>
              <button type="button" className="quiet" onClick={() => write(shown.ruling.incident)}>
                Change the description
              </button>
              {shown.ruling.share && (
                <ShareButton href={`${PATH}/${shown.ruling.share}`} title={`Was that legal? ${TITLES[shown.ruling.outcome]}.`} label="Share verdict" />
              )}
            </div>
            {recorded && shown.ruling.share?.includes(".") && (
              <Rating
                key={shown.id}
                share={shown.ruling.share}
                refused={shown.ruling.outcome === "not_covered"}
                verdict={shown.rating}
                onVerdict={(rating) => {
                  const rated = { ...shown, rating };
                  setShown(rated);
                  if (rated.id) keep(rated);
                }}
              />
            )}
          </VerdictSheet>
        </div>
      ) : working ? (
        <div className="case">
          <Row title="What happened">
            <p className="incident">{working.incident}</p>
          </Row>
          <Row title="Being read">
            <p className="reading">{working.stage ? STAGES[working.stage] : "Sent to PitWall"}…</p>
            {working.slow && (
              <p className="wake">
                <b>Tyre warmers on.</b> The free server cools down when nobody asks and needs about 40 seconds to warm up.
              </p>
            )}
            {working.passages.length > 0 && (
              <ul className="read-list">
                {[...new Map(working.passages.map((p) => [p.article_id, p])).values()].map((p) => (
                  <li key={p.article_id}>
                    <span className="article-id">{p.article_id}</span> {p.title}
                  </li>
                ))}
              </ul>
            )}
          </Row>
        </div>
      ) : (
        <form className="legal-form" onSubmit={submit}>
          {problem && (
            <p className="error" role="alert">
              {problem}
            </p>
          )}
          <label htmlFor="incident">What happened?</label>
          <textarea
            id="incident"
            ref={field}
            rows={3}
            value={text}
            maxLength={MAX_CHARS}
            placeholder="A driver leaves the pits under a red light…"
            aria-describedby="incident-hint"
            onChange={(e) => {
              setText(e.target.value);
              setProblem(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
            }}
          />
          <div className="legal-send">
            <p id="incident-hint">
              Say when it was, in practice, qualifying or the race: the penalty can depend on it. You don&apos;t have to know the
              rule. Names aren&apos;t needed.
            </p>
            <button type="submit" className="cta" disabled={text.trim().length < MIN_CHARS}>
              Judge it
            </button>
          </div>
        </form>
      )}

      {!working && (
        <nav className="cases" aria-labelledby="cases-title">
          <h2 id="cases-title">{shown ? "Other incidents" : "Or see how one is judged"}</h2>
          <ul>
            {EXAMPLES.filter((e) => e.incident !== shown?.ruling.incident).map(({ slug, label, incident }) => (
              <li key={slug}>
                <Link href={`${PATH}/${slug}`} onClick={(e) => reopen(e, slug)}>
                  <strong>{label}</strong>
                  <span>{incident}</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}

      <p className="legal-note">
        This is what PitWall makes of the F1 regulations, not a decision of the stewards, who see the video and the data. How
        drivers may race each other, and how people behave towards officials, is mostly in the FIA&apos;s International Sporting
        Code, which PitWall doesn&apos;t have.
        {recorded && " Descriptions are kept, without who sent them, to find what PitWall gets wrong: leave out private things."}
      </p>
    </div>
  );
}
