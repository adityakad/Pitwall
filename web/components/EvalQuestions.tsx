"use client";

import Link from "next/link";
import { type PointerEvent, useState } from "react";
import { type EvalQuestion, type Group, OUTCOMES, articleNames, groups, result, tally } from "@/lib/evals";

const FILTERS: { key: string; name: string; keep: (q: EvalQuestion) => boolean }[] = [
  { key: "wrong", name: "What went wrong", keep: (q) => result(q) !== "good" },
  { key: "everyday", name: "In everyday words", keep: (q) => q.group === "everyday" && q.in_scope },
  { key: "next_season", name: "Naming a season", keep: (q) => q.group === "next_season" && q.in_scope },
  { key: "other_sections", name: "Points, money, factory", keep: (q) => q.group === "other_sections" && q.in_scope },
  { key: "outside", name: "Not in the rules", keep: (q) => !q.in_scope },
  { key: "all", name: "All", keep: () => true },
];

/** Every question as a bar, like the mini-sectors of a lap, and below them the questions
 * themselves: first the ones that went wrong. */
export function EvalQuestions({ questions }: { questions: EvalQuestion[] }) {
  const [filter, setFilter] = useState(FILTERS[0]);
  const [pointed, setPointed] = useState<EvalQuestion | null>(null);
  const [picked, setPicked] = useState<EvalQuestion | null>(null);
  const shown = picked ? [picked] : questions.filter(filter.keep);
  const read = pointed ?? picked;
  return (
    <>
      <div className="strips">
        {groups(questions).map((group) => (
          <Strip key={group.key} group={group} picked={picked} onPoint={setPointed} onPick={setPicked} />
        ))}
        <p className="strip-key">
          <span className="key good">right</span>
          <span className="key bad">not right</span>
          {questions.some((q) => result(q) === "out") && <span className="key out">not counted</span>}
          {/* the list below says the same to a keyboard or a screen reader */}
          <span className="strip-read" aria-hidden="true">
            {read ? `${OUTCOMES[read.outcome]}: ${read.question}` : "Pick a bar to see its question."}
          </span>
        </p>
      </div>
      <div className="filters" role="group" aria-label="Which questions to list">
        {FILTERS.filter((f) => f === FILTERS[0] || questions.some(f.keep)).map((f) => (
          <button
            key={f.key}
            type="button"
            aria-pressed={!picked && f === filter}
            onClick={() => {
              setFilter(f);
              setPicked(null);
            }}
          >
            {f.name} <span className="count">{questions.filter(f.keep).length}</span>
          </button>
        ))}
      </div>
      <ul className="asked" aria-label="Questions">
        {shown.map((q) => (
          <Asked key={`${q.id}${picked ? "-picked" : ""}`} q={q} open={!!picked} />
        ))}
      </ul>
    </>
  );
}

function Strip({
  group,
  picked,
  onPoint,
  onPick,
}: {
  group: Group;
  picked: EvalQuestion | null;
  onPoint: (q: EvalQuestion | null) => void;
  onPick: (q: EvalQuestion) => void;
}) {
  const [good, counted] = tally(group.questions);
  const at = (e: PointerEvent) => {
    const i = (e.target as HTMLElement).dataset.i;
    return i ? group.questions[Number(i)] : null;
  };
  return (
    <section className="strip" aria-label={group.name}>
      <h2>
        {group.name}
        <span className="strip-score">
          <strong>{good}</strong> of {counted} right
        </span>
      </h2>
      <div
        className="bars"
        aria-hidden="true"
        onPointerMove={(e) => onPoint(at(e))}
        onPointerLeave={() => onPoint(null)}
        onPointerUp={(e) => {
          const q = at(e);
          if (q) onPick(q);
        }}
      >
        {group.questions.map((q, i) => (
          <i key={q.id} data-i={i} className={`${result(q)}${picked === q ? " picked" : ""}`} />
        ))}
      </div>
    </section>
  );
}

function Asked({ q, open }: { q: EvalQuestion; open: boolean }) {
  return (
    <li>
      <details open={open}>
        <summary>
          <span className={`outcome ${result(q)}`}>{OUTCOMES[q.outcome]}</span>
          <span className="asked-question">{q.question}</span>
        </summary>
        <dl>
          {q.answer && (
            <div>
              <dt>PitWall said</dt>
              <dd>{q.answer}</dd>
            </div>
          )}
          {q.in_scope && (
            <div>
              <dt>The rule is in</dt>
              <dd>
                {articleNames(q.expected)}
                {q.place ? `, ${PLACES[q.place - 1]} in the search results` : ", which the search didn't find"}
              </dd>
            </div>
          )}
          {q.cited.length > 0 && (
            <div>
              <dt>It cited</dt>
              <dd>{articleNames(q.cited)}</dd>
            </div>
          )}
          {q.left_out.length > 0 && (
            <div>
              <dt>It didn&apos;t say</dt>
              {q.left_out.map((fact) => (
                <dd key={fact}>{fact}</dd>
              ))}
            </div>
          )}
          {q.judge && (
            <div>
              <dt>The judge said</dt>
              <dd>{q.judge}</dd>
            </div>
          )}
        </dl>
        <p>
          <Link href={`/?ask=${encodeURIComponent(q.question)}`}>Ask PitWall this</Link>{" "}
          <span className="asked-id">{q.id}</span>
        </p>
      </details>
    </li>
  );
}

const PLACES = ["1st", "2nd", "3rd", "4th", "5th"];
