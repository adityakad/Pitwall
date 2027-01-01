import Link from "next/link";
import { formatCost } from "@/lib/answerText";
import { checkResult, formatTime, lookedTwice, ordinal, searchesIn, steps, tellsHow } from "@/lib/how";
import { entryHref } from "@/lib/regulations";
import type { AskResponse, ReadPassage, Usage } from "@/lib/types";

/** Opens an answer up: what each search found, what the model read, wrote and cost, and what the
 * quote check made of it. Pointing at an article lights it on the map. */
export function HowAnswered({
  response,
  onHover = () => {},
  verdict = false,
}: {
  response: AskResponse;
  onHover?: (entryId: string | null) => void;
  verdict?: boolean; // on "Was that legal?" it is a verdict that was reached, not an answer
}) {
  if (!tellsHow(response)) return null;
  const all = steps(response);
  const total = all.reduce((sum, s) => sum + (s.ms ?? 0), 0);
  return (
    <details className="how">
      <summary>How this was {verdict ? "judged" : "answered"}</summary>
      {total > 0 && (
        <div className="how-times" aria-hidden="true">
          {all.map((s) => (
            <span key={s.key} style={{ flexGrow: s.ms ?? 0 }} title={`${s.name}: ${formatTime(s.ms ?? 0)}`} />
          ))}
        </div>
      )}
      <ol className="how-steps">
        {all.map((step) => (
          <li key={step.key}>
            <h3>
              {verdict && step.key === "generation" ? "Verdict written" : step.name}
              {step.ms != null && <span className="how-time">{formatTime(step.ms)}</span>}
            </h3>
            {step.key === "condense" && (
              <p>
                The search sees one question, so the follow-up became “{response.standalone_question}”
                {response.condense_usage && <> ({tokens(response.condense_usage)})</>}.
              </p>
            )}
            {step.key === "retrieval" && <Search response={response} verdict={verdict} onHover={onHover} />}
            {step.key === "again" && <SecondLook response={response} onHover={onHover} />}
            {step.key === "generation" && response.usage && (
              <p>
                {response.usage.model} read {lookedTwice(response) ? "the first articles, then these" : "these articles"}, {tokens(response.usage)}.
                {response.usage.cost_usd != null && (
                  <> That would cost {formatCost(response.usage.cost_usd)} at list price; PitWall runs on the free tier.</>
                )}
                {response.refusal_reason === "not_supported" &&
                  (verdict ? " It said that none of them is about this." : ` It said they don't answer the question${lookedTwice(response) ? " either" : ""}, so there is no answer.`)}
                {response.refusal_reason === "deleted_rule" && " They don't answer the question. It names a rule the FIA has crossed out, which is never searched or shown to the model, so PitWall says that it was deleted."}
              </p>
            )}
            {step.key === "verify" && <p>{checkResult(response)}</p>}
          </li>
        ))}
      </ol>
      <p className="how-note">
        {response.prepared_on
          ? `This ${verdict ? "verdict" : "answer"} was written ahead of time, by the same steps as any other. `
          : response.cached && "Somebody asked this before: these are the times from then. "}
        <Link href={verdict ? "/evals#verdicts" : "/evals"}>See how often {verdict ? "verdicts" : "answers"} are right</Link>
      </p>
    </details>
  );
}

const tokens = (usage: Usage) =>
  `${usage.input_tokens.toLocaleString("en-GB")} tokens in and ${usage.output_tokens.toLocaleString("en-GB")} out`;

function SecondLook({ response, onHover }: { response: AskResponse; onHover: (entryId: string | null) => void }) {
  const said = response.second_look!;
  const cited = new Set(response.citations.map((c) => c.entry_id));
  const beside = response.read!.filter((p) => p.added === "section" && !cited.has(p.entry_id));
  return (
    <>
      <p>
        The best articles held no answer. Before giving up,{" "}
        {said.length > 0 ? (
          <>a small model said what a rule about this would be about, and PitWall searched for “{said.join("” and “")}”.</>
        ) : (
          <>PitWall looked wider.</>
        )}{" "}
        It also read the rules next to the ones it found.
      </p>
      <Found response={response} read={response.read!.filter((p) => !beside.includes(p))} onHover={onHover} />
      {beside.length > 0 && (
        <p className="how-beside">
          Next to them:{" "}
          {beside.map((p, i) => (
            <span key={p.entry_id}>
              {i > 0 && ", "}
              <Link href={entryHref(p.entry_id)}>{p.article_id}</Link>
            </span>
          ))}
        </p>
      )}
    </>
  );
}

function Search({ response, verdict, onHover }: { response: AskResponse; verdict?: boolean; onHover: (entryId: string | null) => void }) {
  return (
    <>
      <p>
        Two searches rank the articles, one by their words and one by their meaning, and the two lists
        are merged. The model reads the best few, and what belongs with them.
        {verdict && !!response.search_terms?.length && (
          <>
            {" "}
            People don&apos;t talk like a rulebook, so a small model also said what a rule about this would be about:
            “{response.search_terms.join("” and “")}”. Both were searched for too.
          </>
        )}
        {!verdict && !!response.search_terms?.length && (
          <> The question was searched with the rulebook&apos;s own words too: {response.search_terms.join(", ")}.</>
        )}
      </p>
      {!lookedTwice(response) && <Found response={response} read={response.read!} onHover={onHover} />}
    </>
  );
}

function Found({ response, read, onHover }: { response: AskResponse; read: ReadPassage[]; onHover: (entryId: string | null) => void }) {
  const searches = searchesIn(read);
  const cited = new Set(response.citations.map((c) => c.entry_id));
  return (
    <table className="how-found">
      <caption className="visually-hidden">Articles read, and their place in each search</caption>
      <thead>
        <tr>
          <th scope="col">Article</th>
          {searches.map((s) => (
            <th key={s.stage} scope="col" title={s.about}>
              {s.name}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {read.map((p) => (
          <tr
            key={p.entry_id}
            className={cited.has(p.entry_id) ? "cited" : undefined}
            onPointerEnter={() => onHover(p.entry_id)}
            onPointerLeave={() => onHover(null)}
          >
            <th scope="row">
              <Link href={entryHref(p.entry_id)}>
                <span className="article-id">{p.article_id}</span> {p.title}
              </Link>
              {p.applies_from && <span className="star-year"> {p.applies_from}</span>}
              {cited.has(p.entry_id) && <span className="how-cited">cited</span>}
            </th>
            {p.added ? (
              <td colSpan={searches.length} className="how-added">
                {ADDED[p.added] ?? "read with it"}
              </td>
            ) : (
              searches.map((s) => <Place key={s.stage} passage={p} stage={s.stage} />)
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const ADDED: Record<string, string> = {
  related: "adds to one above",
  meaning: "what a term above means",
  other_year: "same rule, other season",
  named: "named in the question",
  section: "next to one above",
};

function Place({ passage, stage }: { passage: ReadPassage; stage: string }) {
  const rank = passage.ranks[stage];
  if (rank == null) return <td title="Not in this search's list">–</td>;
  const score = passage.scores[stage];
  return (
    <td className={rank === 1 ? "first" : undefined} title={score == null ? undefined : `score ${score}`}>
      {ordinal(rank)}
    </td>
  );
}
