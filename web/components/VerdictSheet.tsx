import Link from "next/link";
import { groupCitations, segments } from "@/lib/answerText";
import { PENALTIES, SESSIONS, TITLES, asResponse, inOrder } from "@/lib/legal/ruling";
import type { PenaltyKind, Ruling } from "@/lib/legal/types";
import { entryHref } from "@/lib/regulations";
import type { Citation } from "@/lib/types";
import { CitationCard } from "./CitationCard";
import { HowAnswered } from "./HowAnswered";

/** A ruling, spelt out: the verdict, the rule in its own words, what it costs, and what the
 * description leaves open. */
export function VerdictSheet({
  ruling,
  outdated = false,
  onFact,
  children,
}: {
  ruling: Ruling;
  outdated?: boolean;
  onFact: (fact: string) => void; // judge it again with one more fact
  children?: React.ReactNode; // what can be done with it
}) {
  const { outcome, penalties, general, discretion } = ruling;
  const rules = groupCitations(ruling.rules);
  const cited = new Set(rules.map((r) => r.article_id));
  return (
    <>
      <Row title="Verdict">
        <h2 className="verdict" data-outcome={outcome}>
          {TITLES[outcome]}
        </h2>
        <p className="reason">
          {segments(ruling.reason).map((part, i) =>
            part.kind === "article" && cited.has(part.articleId) ? (
              <a key={i} className="ref" href={`#rule-${part.articleId}`}>
                {part.text}
              </a>
            ) : (
              <span key={i}>{part.text}</span>
            ),
          )}
        </p>
      </Row>

      {rules.length > 0 && (
        <Row title={rules.length === 1 ? "The rule" : "The rules"} heading>
          <ul className="citations" aria-label="Rules that decide it">
            {rules.map((article) => (
              <CitationCard key={article.entry_id} article={article} id={`rule-${article.article_id}`} checked={!outdated} />
            ))}
          </ul>
        </Row>
      )}

      {(penalties.length > 0 || general.length > 0) && (
        <Row title={outcome === "depends" ? "What it would cost" : "What it costs"} heading>
          {penalties.map((penalty) => (
            <div key={penalty.citation.quote} className="cost">
              <Boards kinds={penalty.kinds} />
              {penalty.applies && <p className="cost-when">{sentence(penalty.applies)}</p>}
              <Quoted citation={penalty.citation} />
            </div>
          ))}
          {general.length > 0 && (
            <p className="cost-intro">
              The rule names no penalty of its own. The stewards can choose from these, from the lightest to the heaviest.
            </p>
          )}
          {general.map(({ session, penalties: listed, citation }) => (
            <div key={session} className="cost general">
              <h3>{SESSIONS[session]}</h3>
              <Boards kinds={listed.map((p) => p.kind)} titles={new Map(listed.map((p) => [p.kind, p.text]))} />
              <p className="cost-source">
                <Source citation={citation} />
              </p>
            </div>
          ))}
          {discretion && (
            <div className="cost">
              <h3>And only if it is clear who is to blame</h3>
              <Quoted citation={discretion} />
            </div>
          )}
        </Row>
      )}

      {ruling.open.length > 0 && (
        <Row title="Not said" heading>
          {ruling.open.map(({ question, answers }) => (
            <div key={question} className="open-fact" role="group" aria-label={question}>
              <p>{question}</p>
              <ul>
                {answers.map((answer) => (
                  <li key={answer}>
                    <button type="button" onClick={() => onFact(answer)}>
                      {answer}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          <p className="cost-source">Choose one, and it is judged again with that in it.</p>
        </Row>
      )}

      <Row title="">
        {children}
        <HowAnswered response={asResponse(ruling)} verdict />
      </Row>
    </>
  );
}

/** A line of the sheet: what it is about on the left, what there is to say on the right. */
export function Row({ title, heading = false, children }: { title: string; heading?: boolean; children: React.ReactNode }) {
  const Title = heading ? "h2" : "p";
  return (
    <section className="case-row">
      {title && <Title className="case-label">{title}</Title>}
      <div className="case-body">{children}</div>
    </section>
  );
}

/** Penalties on the boards that are held out from the pit wall. */
function Boards({ kinds, titles }: { kinds: PenaltyKind[]; titles?: Map<PenaltyKind, string> }) {
  return (
    <ul className="boards">
      {inOrder(kinds).map((kind) => (
        <li key={kind} title={titles?.get(kind)}>
          {PENALTIES[kind]}
        </li>
      ))}
    </ul>
  );
}

function Quoted({ citation }: { citation: Citation }) {
  return (
    <>
      <blockquote className="quote">
        <span>{citation.quote}</span>
      </blockquote>
      <p className="cost-source">
        <Source citation={citation} />
      </p>
    </>
  );
}

const Source = ({ citation }: { citation: Citation }) => (
  <Link href={entryHref(citation.entry_id, citation.quote)}>
    Art. {citation.article_id}
    {citation.title && `, ${citation.title}`}
  </Link>
);

/** "in the race" -> "In the race." */
const sentence = (words: string) => `${words[0].toUpperCase()}${words.slice(1).replace(/\.$/, "")}.`;
