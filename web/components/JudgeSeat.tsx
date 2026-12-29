"use client";

import { useRef, useState } from "react";
import { type Round, isRight, judgeIsRight } from "@/lib/judge";
import { when } from "@/lib/season";

/** The judge's job, for visitors: does the rule back the answer? Some answers have a mistake
 * planted in them. Both are scored, the visitor and the judge. */
export function JudgeSeat({ rounds }: { rounds: Round[] }) {
  const [verdicts, setVerdicts] = useState<boolean[]>([]); // "the rules back it", per round
  const [at, setAt] = useState(0);
  const next = useRef<HTMLButtonElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  const round = rounds[at];
  const given = verdicts.length > at;
  const done = verdicts.length === rounds.length;
  const you = verdicts.map((v, i) => isRight(rounds[i], v));
  const model = verdicts.map((_, i) => judgeIsRight(rounds[i]));
  const score = (marks: boolean[]) => marks.filter(Boolean).length;

  function give(backed: boolean) {
    setVerdicts([...verdicts, backed]);
    requestAnimationFrame(() => next.current?.focus({ preventScroll: true }));
  }

  function go() {
    if (done) setVerdicts([]);
    setAt(done ? 0 : at + 1);
    requestAnimationFrame(() => first.current?.focus({ preventScroll: true }));
  }

  return (
    <div className="judge-seat">
      <div className="seat-tally">
        <Marks who="You" marks={you} of={rounds.length} at={at} />
        <Marks who="Judge" marks={model} of={rounds.length} at={at} />
      </div>
      {/* all rounds lie on top of each other, so the buttons below never move */}
      <div className="seat-rounds">
        {rounds.map((r, i) => (
          <Sheet key={r.id} round={r} shown={i === at} verdict={verdicts[i]} />
        ))}
      </div>
      <div className="seat-say">
        {given ? (
          <>
            <p role="status">
              {outcome(round, verdicts[at])}
              {done && ` That makes ${score(you)} of ${rounds.length} for you, and ${score(model)} for the judge.`}
            </p>
            <button type="button" ref={next} onClick={go}>
              {done ? "Start again" : "Next answer"}
            </button>
          </>
        ) : (
          <>
            <button type="button" ref={first} onClick={() => give(true)}>
              The rule backs all of it
            </button>
            <button type="button" onClick={() => give(false)}>
              Something is wrong
            </button>
          </>
        )}
      </div>
    </div>
  );
}

function outcome(round: Round, saysBacked: boolean): string {
  const right = isRight(round, saysBacked);
  if (!round.planted) return right ? "Right, nobody touched this one." : "Nobody touched this one: it is what PitWall answered.";
  const mistake = round.was
    ? `“${round.answer.slice(...round.planted)}” was “${round.was}”.`
    : "The last sentence was made up.";
  const judge = round.caught
    ? right
      ? "The judge saw it too."
      : "The judge saw it."
    : right
      ? "The judge missed it."
      : "The judge missed it too.";
  return `${mistake} ${right ? "You saw it." : "You missed it."} ${judge}`;
}

function Sheet({ round, shown, verdict }: { round: Round; shown: boolean; verdict?: boolean }) {
  const given = verdict !== undefined;
  const [start, end] = round.planted ?? [0, 0];
  return (
    <div className="seat-sheet" data-shown={shown || undefined} inert={!shown}>
      <h4>{round.question}</h4>
      {round.rules.map((rule) => (
        <blockquote key={rule.article}>
          <span className="article-id">{rule.article}</span>
          {rule.title && ` ${rule.title}`}
          {rule.from && (when(rule.from, null) === "later" ? `, from ${rule.from}` : `, as it was in ${rule.from}`)}
          {rule.paragraphs.map((p, i) => (
            <p key={i}>{p}</p>
          ))}
        </blockquote>
      ))}
      <p className="seat-who">PitWall&apos;s answer</p>
      <p className="seat-answer">
        {given && round.planted ? (
          <>
            {round.answer.slice(0, start)}
            <mark>{round.answer.slice(start, end)}</mark>
            {round.answer.slice(end)}
          </>
        ) : (
          round.answer
        )}
        {given && (
          <span className={`stamp${round.planted ? " planted" : ""}`} aria-hidden="true">
            {round.planted ? "Planted" : "Untouched"}
          </span>
        )}
      </p>
    </div>
  );
}

function Marks({ who, marks, of, at }: { who: string; marks: boolean[]; of: number; at: number }) {
  const right = marks.filter(Boolean).length;
  return (
    <p>
      <span className="visually-hidden">{`${who}: ${right} of ${marks.length} right`}</span>
      <span aria-hidden="true">{who}</span>
      <span className="seat-marks" aria-hidden="true">
        {Array.from({ length: of }, (_, i) => (
          <i key={i} data-mark={i < marks.length ? (marks[i] ? "right" : "wrong") : i === at ? "now" : undefined} />
        ))}
      </span>
      <strong aria-hidden="true">{right}</strong>
    </p>
  );
}
