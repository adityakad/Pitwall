import scores from "@/data/incident-scores.json";
import { formatDay } from "@/lib/answerText";
import { TITLES } from "@/lib/legal/ruling";
import type { Outcome } from "@/lib/legal/types";
import { REPOSITORY } from "@/lib/site";

type Miss = { incident: string; outcome: string | null; expected: string[]; articles: string[]; rule: boolean | null; penalty: boolean | null };
type Group = { n: number; right: number; outcome: number; wrong: Miss[] };

const { unseen, seen } = scores as { unseen: Group; seen: Group };
const title = (outcome: string) => TITLES[outcome as Outcome].toLowerCase();

/** What was wrong with it, in words. */
export function fault(miss: Miss): string {
  const expected = miss.expected.map(title).join(" or ");
  if (!miss.outcome) return "No verdict came back.";
  const said = `PitWall said: ${title(miss.outcome)}`;
  if (!miss.expected.includes(miss.outcome)) return `${said}. Right would be: ${expected}.`;
  const wrong = [miss.rule === false && "the rule", miss.penalty === false && "the penalty"].filter(Boolean);
  return `${said}, which is right, but not ${wrong.join(" and ") || "all it showed with it"}.`;
}

/** How often "Was that legal?" is right. */
export function VerdictScores() {
  return (
    <section id="verdicts" className="verdict-scores">
      <h2>
        Verdicts: right {unseen.right} times out of {unseen.n}
      </h2>
      <p className="intro">
        <a href="/was-that-legal">Was that legal?</a> is tested on incidents of its own. A verdict counts as right when the outcome, the rule
        and the penalty are all right, and no penalty is shown that doesn&apos;t belong to it. Code compares them, not another model.
      </p>
      <p className="intro">
        An incident that something was fixed for says little about the next one, so only new ones count. The first 30 gave 24. Fixing what
        they showed made those right, but the next 30 gave 22: for one in four, the rule itself was never found, because people don&apos;t
        talk like a rulebook. Now a small model first says what a rule about it would be about, and the last 30 gave 25. The
        number above is for those again, by the rules of {scores.season}, on {formatDay(scores.date)}; nothing has been adjusted to them. One
        incident is worth three points, so these differences are small. Of the {seen.n} older ones, {seen.right} are right.
      </p>
      {unseen.wrong.length > 0 && (
        <>
          <h3>What it got wrong</h3>
          <ul>
            {unseen.wrong.map((miss) => (
              <li key={miss.incident}>
                <span>{miss.incident}</span> {fault(miss)}
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="fine">
        An AI model wrote the incidents and their right answers from the rules. No person has checked them.{" "}
        <a href={`${REPOSITORY}/blob/HEAD/evals/incidents.md`}>Every incident and its verdict</a>
      </p>
    </section>
  );
}
