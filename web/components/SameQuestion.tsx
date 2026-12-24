"use client";

import { type PointerEvent, useMemo, useState } from "react";
import { COLUMNS, type Dot, LOWEST, above, byWords, different, same } from "@/lib/rephrased";

const UP = Math.max(...same.map((d) => d.row)) + 1;
const DOWN = Math.max(...different.map((d) => d.row)) + 1;
const GAP = 3; // rows between the heaps: the line to drag runs there
const y = (dot: Dot) => (dot.same ? UP - dot.row - 0.5 : UP + GAP + dot.row + 0.5);
const place = new Map([...same, ...different].map((d) => [`${d.column}:${Math.floor(y(d))}`, d]));

/** Try to find the similarity above which two questions are the same one. There is none: every dot
 * is a pair of questions, and wherever the line stands, some land on the wrong side. */
export function SameQuestion() {
  const [limit, setLimit] = useState(0.9);
  const [pointed, setPointed] = useState<Dot | null>(null);
  const cut = useMemo(() => above(limit), [limit]);
  const shown = pointed ?? cut.worst;

  function point(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const column = Math.floor(((e.clientX - box.left) / box.width) * COLUMNS);
    const row = Math.floor(((e.clientY - box.top) / box.height) * (UP + GAP + DOWN));
    setPointed(place.get(`${column}:${row}`) ?? null);
  }

  return (
    <figure className="same-question">
      <figcaption>
        <label htmlFor="same-limit">Drag the line: from which similarity on is it the same question?</label>
      </figcaption>
      <div className="heaps">
        <svg
          viewBox={`0 0 ${COLUMNS} ${UP + GAP + DOWN}`}
          role="img"
          aria-label={`${same.length} pairs of questions that ask the same, and ${different.length} that don't, by how similar their embeddings are. The two heaps overlap almost everywhere.`}
          onPointerMove={point}
          onPointerDown={point}
          onPointerLeave={() => setPointed(null)}
        >
          {[...same, ...different].map((d, i) => (
            <circle
              key={i}
              cx={d.column + 0.5}
              cy={y(d)}
              r={d === pointed ? 0.75 : 0.39}
              className={`${d.same ? "same" : "apart"}${d.similarity >= limit ? " over" : ""}`}
            />
          ))}
        </svg>
        <span className="cut" style={{ left: `${((limit - LOWEST) / (1 - LOWEST)) * 100}%` }} aria-hidden="true" />
        <span className="heap-name top">Asks the same</span>
        <span className="heap-name bottom">Asks something else</span>
        <input
          id="same-limit"
          type="range"
          min={LOWEST}
          max={1}
          step={0.01}
          value={limit}
          style={{ top: `${((UP + GAP / 2) / (UP + GAP + DOWN)) * 100}%` }}
          onChange={(e) => setLimit(Number(e.target.value))}
          aria-valuetext={`${limit.toFixed(2)}: ${cut.recognised} recognised, ${cut.mixedUp} mixed up`}
        />
      </div>
      <dl>
        <div>
          <dt>From {limit.toFixed(2)} on</dt>
          <dd>
            <strong>{cut.recognised}</strong> of {same.length} recognised
          </dd>
          <dd className={cut.mixedUp ? "wrong" : undefined}>
            <strong>{cut.mixedUp}</strong> wrong answers
          </dd>
        </div>
        <div>
          <dt>By their words</dt>
          <dd>
            <strong>{byWords.recognised}</strong> of {same.length} recognised
          </dd>
          <dd>
            <strong>{byWords.mixedUp}</strong> wrong answers
          </dd>
        </div>
      </dl>
      <p className="pair" aria-hidden={!!pointed}>
        {shown ? (
          <>
            <span>
              {shown.similarity.toFixed(2)} alike, {shown.same ? "and the same question" : "but not the same question"}
            </span>
            {shown.a}
            <br />
            {shown.b}
          </>
        ) : (
          <span>No pair is mixed up here, and hardly any is recognised.</span>
        )}
      </p>
    </figure>
  );
}
