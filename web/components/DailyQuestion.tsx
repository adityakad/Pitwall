"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { RULE_LINES } from "@/lib/atlas";
import { type Results, addDays, lastWeek, loadResults, longDay, readable, saveResult, tally, untilNext, weekday } from "@/lib/daily/days";
import type { Article, Question } from "@/lib/daily/questions";
import { type Swarm, startSwarm } from "@/lib/daily/swarm";
import { entryHref } from "@/lib/regulations";
import { SEASON } from "@/lib/season";
import { ShareButton } from "./ShareButton";

interface Props {
  day: string;
  today: string;
  first: string; // the day the questions began
  question: Question;
  article: Article;
}

export const dailyHref = (day: string, today: string) => (day === today ? "/daily" : `/daily/${day}`);

/** One question on the rules and three choices. The lines of the rulebook stand as a question mark
 * and turn into the answer; everything the picture says is in the text as well. */
export function DailyQuestion({ day, today, first, question, article }: Props) {
  const { choices, right, word } = question;
  const [results, setResults] = useState<Results>({});
  const [pick, setPick] = useState<number | null>(null);
  const [told, setTold] = useState(false); // the points have arrived: the text may say it too
  const [flat, setFlat] = useState(false); // no 3D here

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const railRef = useRef<HTMLDivElement>(null);
  const tagRef = useRef<HTMLSpanElement>(null);
  const swarmRef = useRef<Swarm | null>(null);

  useEffect(() => {
    const saved = loadResults();
    const before = saved[day];
    setResults(saved);
    if (before) {
      setPick(before.pick);
      setTold(true);
    }
    const canvas = canvasRef.current!;
    const swarm = startSwarm(canvas, {
      stage: stageRef.current!,
      rail: railRef.current!,
      tag: tagRef.current!,
      word,
      entry: article.id,
      answered: !!before,
      onReady: () => void (canvas.dataset.drawn = "yes"),
      onLanded: () => setTold(true),
      onFail: () => setFlat(true),
    });
    swarmRef.current = swarm;
    return () => {
      swarm.stop();
      swarmRef.current = null;
    };
  }, [day, word, article.id]);

  function answer(choice: number) {
    if (pick !== null) return;
    setPick(choice);
    setResults(saveResult(day, { pick: choice, right: choice === right }));
    const stage = stageRef.current!;
    if (stage.getBoundingClientRect().top < 0) stage.scrollIntoView({ block: "center" });
    if (flat) setTold(true);
    else swarmRef.current?.answer(choice === right);
  }

  const won = pick === right;
  return (
    <>
      {!flat && (
        <div className="daily-picture" aria-hidden="true" data-scene>
          <canvas ref={canvasRef} />
          <span ref={tagRef}>{article.name}</span>
        </div>
      )}
      <div ref={stageRef} className="daily-stage" aria-hidden="true">
        {flat && <span>{told ? word : "?"}</span>}
      </div>
      <div ref={railRef} className="daily-rail" aria-hidden="true" />

      <section className={told ? "daily-ask told" : "daily-ask"}>
        <p className="daily-day">
          {day === today ? "Today's question," : "The question of"} <time dateTime={day}>{longDay(day)}</time>
        </p>
        <h1>{question.question}</h1>
        <ul className="daily-choices" aria-label="Choices">
          {choices.map((choice, i) => {
            const mark = !told ? (i === pick ? "picked" : "") : i === right ? "right" : i === pick ? "wrong" : "other";
            return (
              <li key={choice}>
                <button type="button" className={mark} disabled={pick !== null} onClick={() => answer(i)}>
                  <span>{choice}</span>
                  {mark === "right" && <small>{won ? "Your answer, and it's right" : "This is right"}</small>}
                  {mark === "wrong" && <small>Your answer</small>}
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      <div className="daily-result" role="status">
        {told && (
          <>
            <div className="daily-rule">
              <h2 className={won ? "won" : "lost"}>{won ? "Right." : "Not this time."}</h2>
              <p>
                {article.lines === 1 ? "One line" : `${article.lines} lines`} of {RULE_LINES.toLocaleString("en")} settle{article.lines === 1 && "s"} it:{" "}
                <Link href={entryHref(article.id, question.quote)}>{article.name}</Link>, {article.title}
                {article.year && (article.year > SEASON ? `, from ${article.year} on` : `, as it was in ${article.year}`)}.
              </p>
              <blockquote className="quote">
                <span>{readable(question.quote)}</span>
              </blockquote>
              <p>{question.why}</p>
              <div className="daily-actions">
                <ShareButton
                  href={`/daily/${day}`}
                  title="PitWall's question of the day"
                  text={`${question.question} ${won ? "I knew it." : "I didn't know."} Do you?`}
                  label="Ask a friend"
                />
                <Link href={`/?ask=${encodeURIComponent(question.question)}`}>Ask PitWall about it</Link>
              </div>
            </div>
            <Week day={day} today={today} first={first} results={results} />
          </>
        )}
      </div>
    </>
  );
}

/** The last seven days, coloured like the sectors on a timing screen. */
function Week({ day, today, first, results }: Pick<Props, "day" | "today" | "first"> & { results: Results }) {
  const [left, setLeft] = useState("");
  useEffect(() => {
    const tell = () => setLeft(untilNext());
    tell();
    const timer = setInterval(tell, 30_000);
    return () => clearInterval(timer);
  }, []);

  const { right, of } = tally(results);
  const days = lastWeek(first, today);
  const missed = days.filter((d) => !results[d]).length;
  return (
    <nav className="daily-week" aria-label="The last days">
      <h2>
        {right} of {of} right
      </h2>
      <ol>
        {days.map((d) => {
          const played = results[d];
          const state = !played ? "open" : played.right ? "won" : "lost";
          return (
            <li key={d}>
              <Link href={dailyHref(d, today)} className={state} aria-current={d === day ? "page" : undefined} aria-label={`${longDay(d)}: ${{ open: "not answered yet", won: "right", lost: "wrong" }[state]}`}>
                <i aria-hidden="true">{{ open: "?", won: "✓", lost: "✕" }[state]}</i>
                <span>{weekday(d)}</span>
              </Link>
            </li>
          );
        })}
      </ol>
      <p>
        {missed > 0 && `${missed === 1 ? "One day is" : `${missed} days are`} still open. `}
        {left && `The next question comes in ${left}.`}
      </p>
      {day !== today && !results[addDays(day, 1)] && (
        <Link className="daily-next" href={dailyHref(addDays(day, 1), today)}>
          {addDays(day, 1) === today ? "Today's question" : "The day after"}
        </Link>
      )}
    </nav>
  );
}
