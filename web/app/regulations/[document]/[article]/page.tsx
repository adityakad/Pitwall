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
  type Season,
  entryHref,
  entryIdFrom,
  entryLabel,
  getEntry,
  seasonHref,
  seasonLabel,
  shownSeason,
} from "@/lib/regulations";
import { closestRules, placeOf } from "@/lib/related";
import { sectionName } from "@/lib/sections";

export const dynamic = "force-dynamic";

type Query = { quote?: string | string[]; season?: string | string[] };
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
    title: `${entryLabel(entry)}${entry.applies_from ? ` (from ${entry.applies_from})` : ""} · PitWall`,
    description: entry.text.slice(0, 200),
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
  const later = season && season.kind !== "current" ? season : undefined;
  const ask = `Explain ${isAppendix ? entry.title ?? entry.article_id : `Art. ${entry.article_id}`}${later ? ` (from ${later.year})` : ""} of the ${sectionName(entry.document)}.`;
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
          <Status entry={entry} later={later} />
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
        <div className={seasons.length > 1 || later ? "rule with-seasons" : "rule"}>
          {(seasons.length > 1 || later) && (
            <Seasons seasons={seasons} shown={shown} />
          )}
          {later && later.edits.length > 0 && (
            <label className="compare">
              {/* a quote is read as it stands, so the marks wait until asked for */}
              <input type="checkbox" defaultChecked={!quote} key={`${later.year}`} />
              <span>
                Compared with {later.year - 1}: <ins>new words</ins> and <del>words that go</del>
              </span>
            </label>
          )}
          <EntryText
            text={entry.text}
            quote={quote}
            edits={later?.edits}
            terms={entry.terms}
            references={entry.references}
          />
          <p className="ask-about">
            <Link href={`/?ask=${encodeURIComponent(ask)}`}>Ask PitWall about this article</Link>
          </p>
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

/** The later rulebook has the same words: where to see them. */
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

/** Is this the rule today, or one approved for later? */
function Status({ entry, later }: { entry: Entry; later?: Season }) {
  const from = later?.year ?? entry.applies_from;
  if (from) {
    return (
      <span className="badge future">
        Approved change: {seasonLabel(from, later ? later.until : entry.applies_until).toLowerCase()}
      </span>
    );
  }
  return (
    <span className="badge current">
      Current rule{entry.applies_until ? `, until the end of ${entry.applies_until}` : ""}
    </span>
  );
}
