import type { Metadata } from "next";
import { EvalQuestions } from "@/components/EvalQuestions";
import { JudgeSeat } from "@/components/JudgeSeat";
import { PageHeader } from "@/components/PageHeader";
import { SameQuestion } from "@/components/SameQuestion";
import { VerdictScores } from "@/components/VerdictScores";
import { formatDay } from "@/lib/answerText";
import { type Count, type EvalQuestion, type Run, bests, evals, percent, tally } from "@/lib/evals";
import { caught, judge, kinds, planted, rounds } from "@/lib/judge";
import { REPOSITORY } from "@/lib/site";

const [right, counted] = tally(evals.questions);

export const metadata: Metadata = {
  title: "How often PitWall is right",
  description: `${right} of ${counted} questions with known answers, how the scores moved, and what they decided.`,
};

export default function EvalsPage() {
  const last = evals.runs.at(-1)!;
  const invented = WORDINGS.reduce((n, { key }) => n + (last[key]?.false_changes ?? 0), 0);
  return (
    <div className="page">
      <PageHeader />
      <main id="content" className="page-main evals">
        <h1>
          Right {right} times out of {counted}
        </h1>
        <p className="lede">
          PitWall is tested on {evals.questions.length} questions with known answers. An answer is right
          when it cites the correct article, quotes it word for word, says nothing its quotes
          don&apos;t back, and leaves out no exception that matters. When the rules don&apos;t say, the right answer is to refuse.
        </p>
        <EvalQuestions questions={evals.questions} />
        <p className="fine">
          Run on {formatDay(evals.date)}. Answers by {evals.model}, checked by code and by a second
          model, {evals.judge}. Half of them took less than {(evals.p50_ms / 1000).toFixed(1)} s, and a
          thousand would cost ${(evals.cost_usd * 1000).toFixed(2)} at list price. {invented || "None"} of the
          answers made up a rule change.
        </p>
        <Runs runs={evals.runs} />
        <VerdictScores />
        <Decisions />
        <Limits />
      </main>
      <footer className="page-footer">
        <a href={REPOSITORY}>Code on GitHub</a> · Not affiliated with the FIA.
      </footer>
    </div>
  );
}

/* --- how the scores moved -------------------------------------------------------------- */

const COLUMNS: { key: "found" | "cited" | "faithful" | "complete"; name: string }[] = [
  { key: "found", name: "Rule found" },
  { key: "cited", name: "Rule cited" },
  { key: "faithful", name: "Fully backed" },
  { key: "complete", name: "Nothing left out" },
];
const WORDINGS: { key: EvalQuestion["group"]; name: string }[] = [
  { key: "rulebook", name: "Rulebook's words" },
  { key: "everyday", name: "Everyday words" },
  { key: "next_season", name: "Naming a season" },
  { key: "other_sections", name: "Points, money, factory" },
];

function Runs({ runs }: { runs: Run[] }) {
  const best = WORDINGS.map(({ key: wording }) =>
    COLUMNS.map(({ key }) => bests(runs.map((r) => r[wording]?.[key] ?? null))),
  );
  return (
    <section className="runs">
      <h2>How the scores moved</h2>
      <p className="intro">
        The first questions were written with the rulebook open, and share its words. Then came 32 the
        way people ask them (&quot;how much does the car weigh?&quot;, where the rules say
        &quot;mass&quot;). The search had found the right rule for 94% of the first ones, and found it for
        64% of these. As on a timing screen, <span className="best-word">purple</span> is the best so far.
      </p>
      <table className="run-table">
        <thead>
          <tr>
            <td />
            {COLUMNS.map((c) => (
              <th key={c.key} scope="col">
                {c.name}
              </th>
            ))}
          </tr>
        </thead>
        {runs.map((run, i) => (
          <tbody key={`${run.date}-${run.commit}`}>
            <tr className="run">
              <th scope="rowgroup" colSpan={COLUMNS.length + 1}>
                <strong>{run.name}</strong>
                <span>
                  {formatDay(run.date).replace(/ \d+$/, "")}. {run.changed}
                </span>
              </th>
            </tr>
            {WORDINGS.map((w, wi) => {
              const scores = run[w.key];
              return (
                scores && (
                  <tr key={w.key}>
                    <th scope="row">{w.name}</th>
                    {COLUMNS.map((c, ci) => (
                      <Score key={c.key} count={scores[c.key] ?? null} best={best[wi][ci][i]} />
                    ))}
                  </tr>
                )
              );
            })}
          </tbody>
        ))}
      </table>
    </section>
  );
}

function Score({ count, best }: { count: Count | null; best: boolean }) {
  if (!count) return <td className="none">not checked</td>;
  return (
    <td className={best ? "best" : undefined}>
      <strong>{percent(count)}</strong>
      {best && <span className="visually-hidden"> (best so far)</span>}
      <span>
        {count[0]} of {count[1]}
      </span>
    </td>
  );
}

/* --- what the numbers decided ------------------------------------------------------------- */

// Articles found in the first five results, of the everyday and the 85 rulebook questions, with all
// six sections for both seasons, 1 January 2027 (README, "Search alone").
const SEARCHES = [
  { name: "By words", everyday: 76, rulebook: 80 },
  { name: "By meaning", everyday: 82, rulebook: 80 },
  { name: "Both, merged", everyday: 92, rulebook: 82, used: true },
  { name: "Both, then reranked", everyday: 88, rulebook: 83 },
];

// The same measure on the first 31 everyday questions, before lists and tables were searched item by
// item (README, "Everyday words").
const REWORDINGS = [
  { name: "The question as asked", everyday: 21, rulebook: 81 },
  { name: "Reworded by an AI model", everyday: 24, rulebook: 77 },
  { name: "As asked, plus the rewording", everyday: 26, rulebook: 80 },
  { name: "As asked, plus a word list", everyday: 28, rulebook: 82, used: true },
];

// Questions e096 to e143, by the version before and the one after, 1 January 2027 (README, "Results").
const KEPT_ASIDE = [
  { name: "One search, then a refusal", count: 35, of: 48 },
  { name: "A second look first, and long lists read whole", count: 43, of: 48, used: true },
];

function Decisions() {
  return (
    <section className="decisions" id="decisions">
      <h2>What the numbers decided</h2>

      <article>
        <h3>Search twice, by words and by meaning</h3>
        <div>
          <p>
            Keyword search finds &quot;C5.2.10&quot; and exact terms. Embeddings find a rule that says the
            same thing in other words. Each misses what the other finds, so PitWall runs both and merges
            the two rankings. The merge uses places, not scores, because the two scores can&apos;t be
            compared.
          </p>
        </div>
        <Bars caption="The right rule is in the first five results" rows={SEARCHES} of={119} />
      </article>

      <article>
        <h3>No reranker, though it is the textbook next step</h3>
        <div>
          <p>
            A second model can read the best 30 results again and reorder them. In the first full test it
            found one more rule than plain hybrid search (81 against 80 of 85), but the answers cited the
            right one less often (78 against 79). Now it finds five fewer of all 255. It also adds 0.9
            seconds to every question, and needs about 560 MB on a host that stops at 512.
          </p>
        </div>
      </article>

      <article>
        <h3>A word list, not another AI call</h3>
        <div>
          <p>
            Visitors say &quot;engine&quot; and &quot;season&quot;; the rules say &quot;Power Unit&quot; and
            &quot;Championship&quot;. The usual fix is to have a model reword the question. A short list of
            such words, added to the search, found more, and costs no call, no wait and no quota. It was
            written looking at only half of the everyday questions, so that the other half could test it.
          </p>
        </div>
        <Bars caption="The same measure, by what is searched for" rows={REWORDINGS} of={31} />
      </article>

      <article>
        <h3>Look again before saying no</h3>
        <div>
          <p>
            On new questions, most mistakes were refusals although the rules do have the answer. Who asks
            &quot;Can teams fix their cars while the race is red-flagged?&quot; shares no word with &quot;work
            during a suspension&quot;. So before PitWall refuses, a small model says what such a rule would be
            about. PitWall searches for that, and reads the rules next to what it finds. To measure it, 48 questions were kept
            aside, and nobody looked at how PitWall did on them until this was built. It still refuses every
            question the rules don&apos;t answer.
          </p>
        </div>
        <Shares caption="Right answers to 48 questions nobody had looked at" rows={KEPT_ASIDE} />
      </article>

      <article>
        <h3>No quote, no answer</h3>
        <div>
          <p>
            Asking a model for sources doesn&apos;t make them real. Each citation has to quote its article,
            and code looks for that quote in the article. Quotes that aren&apos;t there are dropped, and an
            answer without any becomes a refusal. The check was too strict at first: one rule refused 4 times
            out of 12 over a word the model had miscopied. A slip of one word in a long quote now gets the
            article&apos;s own words instead, unless the word has a number in it.
          </p>
        </div>
      </article>

      <article>
        <h3>Time to think, not more instructions</h3>
        <div>
          <p>
            With the whole rulebook to read, answers got worse: one more instruction for each mistake made them
            longer, and less direct. Then the model was given time to think before it answers. Of 30 hard questions it had
            15 right before and 23 after. An answer now takes about five seconds instead of one and a half. On the free tier it costs nothing more.
          </p>
        </div>
      </article>

      <article>
        <h3>Citing the right rule isn&apos;t enough</h3>
        <div>
          <p>
            Asked how many power units a driver may use in 2027, PitWall gave the limits and cited the right
            article. It also said that only new manufacturers get one more of each part, when every driver
            does. The test would have counted that as right. Now each question lists the facts its answer
            must state, a model points to the words that state them, and code checks that those words are in
            the answer. That took seven answers off the list of right ones.
          </p>
        </div>
      </article>

      <article>
        <h3>Similar questions aren&apos;t the same question</h3>
        <div>
          <p>
            A question that was asked before shouldn&apos;t cost another AI call, in whatever words it comes.
            The usual test is how similar two questions are to an embedding model. But asking when the pit exit
            opens and asking when it closes are 0.97 alike. So PitWall compares the words: those for the same
            thing become one, and all that is left has to match. It misses many, which costs a call. On thirty new questions, tried once after the
            rules were written, it recognised 21 of 60 rewordings and mixed up one of 192 pairs. That one
            is fixed, and a test keeps the count at none.
          </p>
        </div>
        <SameQuestion />
      </article>

      {kinds.length > 0 && (
        <article id="judge">
          <h3>The judge is tested too</h3>
          <div>
            <p>
              Nearly all answers are right, so a judge that approves everything would look good as well. That is
              why code plants a mistake in answers that passed, and the same judge, {judge}, marks them again.
              It found {caught} of {planted}. Take its seat: some of these answers have a mistake planted in
              them, and some are as PitWall wrote them.
            </p>
          </div>
          <JudgeSeat rounds={rounds} />
          <Shares
            caption="Planted mistakes that the judge found"
            rows={kinds.map((k) => ({ name: k.name, count: k.caught, of: k.of }))}
          />
        </article>
      )}

      <article>
        <h3>Next year&apos;s rules are compared by code</h3>
        <div>
          <p>
            The FIA prints the rules for a later season as whole articles, not as a list of what is new. Asked to
            spot the difference, the model saw changes where there were none. Now code compares the texts and
            hands the model the exact difference, and a sentence about a change that no rule backs is taken
            out. The evals count false changes, and a single one fails the build.
          </p>
        </div>
      </article>
    </section>
  );
}

/** One measure for each way of doing it: the bars show the everyday questions, where the ways
 * differ most, and the figures both. The one PitWall uses stands out. */
function Bars({ caption, rows, of }: { caption: string; of: number; rows: { name: string; everyday: number; rulebook: number; used?: boolean }[] }) {
  return (
    <table className="ways">
      <caption>{caption}</caption>
      <thead>
        <tr>
          <td />
          <th scope="col">Everyday words</th>
          <th scope="col">Rulebook&apos;s words</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.name} className={row.used ? "used" : undefined}>
            <th scope="row">
              {row.name}
              {row.used && <span className="visually-hidden"> (used by PitWall)</span>}
            </th>
            <td className="bar">
              <span style={{ width: `${(row.everyday / of) * 100}%` }} />
              <strong>{row.everyday}</strong> of {of}
            </td>
            <td>
              <strong>{row.rulebook}</strong> of 85
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** How many of how many, as bars. The one PitWall uses stands out. */
function Shares({ caption, rows }: { caption: string; rows: { name: string; count: number; of: number; used?: boolean }[] }) {
  return (
    <table className="ways caught">
      <caption>{caption}</caption>
      <tbody>
        {rows.map((row) => (
          <tr key={row.name} className={row.used ? "used" : undefined}>
            <th scope="row">
              {row.name}
              {row.used && <span className="visually-hidden"> (used by PitWall)</span>}
            </th>
            <td className="bar">
              <span style={{ width: `${(row.count / row.of) * 100}%` }} />
              <strong>{row.count}</strong> of {row.of}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/* --- what they don't show ------------------------------------------------------------------- */

function Limits() {
  return (
    <section className="limits">
      <h2>What these numbers don&apos;t show</h2>
      <ul>
        <li>
          <strong>The test is small.</strong> One question is worth a point in everyday words, and more in the
          other groups, so a difference of two or three points between runs is noise.
        </li>
        <li>
          <strong>An AI model drafted the questions</strong> from the regulations. A person has since
          reviewed {evals.unreviewed ? `all but ${evals.unreviewed} new or changed ones` : "them all"}, and
          corrected the expected answers of seven. The others were checked only by the model that wrote them.
        </li>
        <li>
          <strong>One judge.</strong> Whether an answer is fully backed, and whether it leaves something out, is
          decided by a single model, different from the one that answers. It is tested with planted mistakes, but
          nobody has checked yet how often it agrees with a person.
        </li>
        <li>
          <strong>Complete means a fixed list.</strong> An AI model wrote the facts each answer must state,
          from the rules, and no person has checked those lists yet. An exception that isn&apos;t on the
          list isn&apos;t missed.
        </li>
      </ul>
      <p>
        The questions, the scoring and every miss are in the repository:{" "}
        <a href={`${REPOSITORY}/blob/HEAD/evals/results.md`}>detailed results</a>,{" "}
        <a href={`${REPOSITORY}/blob/HEAD/evals/questions.jsonl`}>all questions</a>,{" "}
        <a href={`${REPOSITORY}/tree/HEAD/src/pitwall/evals`}>the code that scores them</a>.
      </p>
    </section>
  );
}
