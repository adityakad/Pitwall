import type { Metadata } from "next";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { EntryText } from "@/components/EntryText";
import { RulePlace } from "@/components/RulePlace";
import { Seasons } from "@/components/Seasons";
import { labelFor } from "@/lib/atlas";
import {
  type Entry,
  type Printed,
  entryHref,
  entryIdFrom,
  entryLabel,
  getEntry,
  seasonHref,
  shownSeason,
} from "@/lib/regulations";
import { type Kind, LOG, issueNumber, longDate, shortDate, storyOf } from "@/lib/log";
import { closestRules, placeOf } from "@/lib/related";
import { NEWEST, type When, seasonLabel, when, yearLabel } from "@/lib/season";
import { sectionName } from "@/lib/sections";

export const dynamic = "force-dynamic";

type Query = { quote?: string | string[]; season?: string | string[]; compare?: string | string[] };
type Props = {
  params: Promise<{ document: string; article: string }>;
  searchParams: Promise<Query>;
};

const one = (value: string | string[] | undefined) => (typeof value === "string" ? value : undefined);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { document, article } = await params;
  const entry = await getEntry(entryIdFrom(document, article));
  if (!entry) return { title: "Not found · PitWall" };
  return {
    title: `${entryLabel(entry)}${entry.applies_from ? ` (${yearLabel(entry.applies_from).toLowerCase()})` : ""} · F1 ${sectionName(entry.document)} · PitWall`,
    description: entry.text.replace(/[|\s]+/g, " ").slice(0, 200),
    alternates: { canonical: entryHref(entry.id) },
  };
}

export default async function EntryPage({ params, searchParams }: Props) {
  const { document, article } = await params;
  const query = await searchParams;
  const quote = one(query.quote);
  const entry = await getEntry(entryIdFrom(document, article));
  if (!entry) notFound();

  const seasons = entry.seasons ?? [];
  const shown = shownSeason(entry, one(query.season));
  const season = seasons[shown];
  // The rulebook repeats a text that comes back; both copies open on the same page.
  if (season && season.entry_id !== entry.id && !quote) redirect(seasonHref(season, seasons));

  const isAppendix = entry.article_id.startsWith("Appendix");
  const heading = isAppendix
    ? `${entry.article_id}${entry.title ? `: ${entry.title}` : ""}`
    : `Art. ${entry.article_id}`;
  const pages = entry.page === entry.page_end ? `page ${entry.page}` : `pages ${entry.page}–${entry.page_end}`;
  const changed = season && season.kind !== "current" ? season : undefined; // from the text before
  const { year, until } = season ?? { year: entry.applies_from, until: entry.applies_until };
  const state = when(year, until);
  const ask = `Explain ${isAppendix ? entry.title ?? entry.article_id : `Art. ${entry.article_id}`}${state === "later" ? ` (from ${year})` : ""} of the ${sectionName(entry.document)}${state === "past" ? ` as it was in ${year}` : ""}.`;
  const place = placeOf(entry.id);
  const closest = closestRules(entry.id);

  return (
    <article className="entry">
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
        <Link href={`/regulations/${entry.document}`}>{sectionName(entry.document)}</Link>
        {entry.heading_path.map((h) => (
          <span key={h}>{h}</span>
        ))}
      </nav>

      <header className="entry-head">
        <h1>
          {heading}
          {!isAppendix && entry.title && <span> {entry.title}</span>}
        </h1>
        <p className="entry-meta">
          <Status state={state} from={year} until={until} />
          {entry.repeated && <Repeated by={entry.repeated} />}
          <span>
            {entry.document_title}, {entry.issue}, {pages}
          </span>
          {entry.pdf_url && (
            <a href={entry.pdf_url} target="_blank" rel="noreferrer">
              Open in the official PDF ↗
            </a>
          )}
        </p>
      </header>

      <div className="entry-body">
        <div className={seasons.length > 1 || changed ? "rule with-seasons" : "rule"}>
          {(seasons.length > 1 || changed) && (
            <Seasons seasons={seasons} shown={shown} />
          )}
          {changed && changed.edits.length > 0 && (
            <label className="compare">
              {/* a quote, and the rule in force, are read as they stand: the marks wait until asked for */}
              <input type="checkbox" defaultChecked={!quote && (state === "later" || !!query.compare)} key={`${changed.year}`} />
              <span>
                Compared with {changed.year - 1}: <ins>new words</ins> and <del>words that {state === "later" ? "go" : "went"}</del>
              </span>
            </label>
          )}
          <EntryText
            text={entry.text}
            quote={quote}
            edits={changed?.edits}
            terms={entry.terms}
            references={entry.references}
          />
          <p className="ask-about">
            <Link href={`/?ask=${encodeURIComponent(ask)}`}>Ask PitWall about this article</Link>
          </p>
          <Story id={entry.id} season={until && until < NEWEST ? until : NEWEST} />
        </div>

        {(place || closest.length > 0) && (
          <aside className="entry-aside" aria-label="Where this rule belongs">
            {place && (
              <RulePlace key={entry.id} id={entry.id} place={place} closest={closest.map((e) => e.id)} />
            )}
            {closest.length > 0 && (
              <section className="closest">
                <h2>Closest in meaning</h2>
                <ul>
                  {closest.map((e) => {
                    const { name, title } = labelFor(e);
                    return (
                      <li key={e.id}>
                        <Link href={entryHref(e.id)}>
                          <span className="article-id">{name}</span>
                          <span>{title ?? "Defined term"}</span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
          </aside>
        )}
      </div>

      <nav className="prev-next" aria-label="Neighbouring articles">
        {entry.previous ? (
          <Link href={entryHref(entry.previous.id)} rel="prev">
            ← {entryLabel(entry.previous)}
          </Link>
        ) : (
          <span />
        )}
        {entry.next && (
          <Link href={entryHref(entry.next.id)} rel="next">
            {entryLabel(entry.next)} →
          </Link>
        )}
      </nav>
    </article>
  );
}

const DID: Record<Kind, string> = { amended: "reworded", new: "added", moved: "renumbered", removed: "removed" };
const FIRST = LOG.reduce((first, { date }) => (date < first ? date : first), LOG[0].date);

/** Every issue that changed the rule, from the log. */
function Story({ id, season }: { id: string; season: number }) {
  const story = storyOf(id, season);
  if (!story.length) return null;
  return (
    <section className="rule-story" aria-labelledby="story-heading">
      <h2 id="story-heading">
        {story.length === 1 ? "One issue has" : `${story.length} issues have`} changed this rule since {longDate(FIRST)}
      </h2>
      <ol>
        {story.map(({ issue, kind, href }) => (
          <li key={issue.slug}>
            <time dateTime={issue.date}>
              {shortDate(issue.date)} {issue.date.slice(0, 4)}
            </time>
            <Link href={href} prefetch={false}>
              {issue.season} rulebook, {issueNumber(issue)}
            </Link>
            <span>{DID[kind]}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Another season's rulebook has the same words: where to see them. */
function Repeated({ by: { season, page, issue, pdf_url } }: { by: Printed }) {
  const place = `the same in ${season} (${issue}, page ${page})`;
  return pdf_url ? (
    <span>
      Word for word{" "}
      <a href={pdf_url} target="_blank" rel="noreferrer">
        {place} ↗
      </a>
    </span>
  ) : (
    <span>Word for word {place}</span>
  );
}

/** Is this the rule today, one approved for later, or one that has ended? */
function Status({ state, from, until }: { state: When; from: number | null; until?: number | null }) {
  if (state === "now") return <span className="badge current">Current rule{until ? `, until the end of ${until}` : ""}</span>;
  const label = seasonLabel(from!, until).toLowerCase();
  if (state === "later") return <span className="badge future">Approved change: {label}</span>;
  return <span className="badge gone">No longer in force: {label}</span>;
}
