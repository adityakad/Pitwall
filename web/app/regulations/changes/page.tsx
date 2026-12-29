import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { ChangesCar } from "@/components/ChangesCar";
import { PitBoard } from "@/components/PitBoard";
import { chapterName } from "@/lib/atlas";
import { type CarFile, carHref } from "@/lib/car";
import { type ChangedChapter, byChapter, changesHref, countByPart, filterFrom, matching, scopeOf, seasonsOf, tally } from "@/lib/changes";
import {
  type ChangedEntry,
  type Words,
  entryHref,
  getChangedNumbers,
  getChanges,
  getDocuments,
} from "@/lib/regulations";
import { PARTS } from "@/lib/scene/parts";
import { NEWEST, SEASON, changesTitle } from "@/lib/season";
import { SECTIONS, sectionShort } from "@/lib/sections";
import car from "@/public/car.json";

export const metadata: Metadata = {
  title: `${changesTitle()} · PitWall`,
  description: `Every rule that ${SEASON < NEWEST ? "changes" : "changed"} in the ${NEWEST} F1 regulations, compared with ${NEWEST - 1} word by word.`,
};
export const dynamic = "force-dynamic";

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export default async function ChangesPage({ searchParams }: Props) {
  const [changes, numbers, documents, query] = await Promise.all([
    getChanges(),
    getChangedNumbers(),
    getDocuments(),
    searchParams,
  ]);
  const seasons = seasonsOf(changes);
  const filter = filterFrom(query, seasons);
  const { season } = filter;
  const all = matching(changes, { season });
  const shown = matching(changes, filter);
  const chapters = byChapter(shown, !!filter.part);
  const perPart = countByPart(changes, season);
  const most = Math.max(...perPart.values());
  const published = documents.some((d) => [...(d.earlier ?? []), d, ...(d.later ?? [])].some((r) => r.season === season));
  const begun = season <= SEASON;
  const sections = SECTIONS.filter(({ key }) => all.some((c) => c.entry.document === key));
  const boxes = (car as unknown as CarFile).seasons[season]?.boxes.some((b) => b.moved.length);
  const href = (next: Partial<typeof filter>) => changesHref({ season, ...next }, seasons);

  return (
    <div className="changes">
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>{begun ? `What changed in ${season}` : "What changes next"}</h1>
      <p className="lede">
        {published
          ? `The FIA has published the rulebook for ${season}. PitWall compared every article in all six sections with the one before, word by word.`
          : `The rulebooks already hold some rules for ${season}. PitWall compared them with the season before, word by word.`}
      </p>

      <nav className="season-links" aria-label="Season">
        {seasons.map((year) => {
          const { length } = matching(changes, { season: year });
          return (
            <Link key={year} href={changesHref({ season: year }, seasons)} aria-current={year === season ? "page" : undefined} scroll={false}>
              <strong>{year}</strong>
              <span>
                {length === 1 ? "1 rule" : `${length} rules`} {year <= SEASON ? "changed" : length === 1 ? "changes" : "change"}
              </span>
            </Link>
          );
        })}
      </nav>

      <div className="changes-hero">
        <ChangesCar ids={all.map((c) => c.entry.id)} season={season} seasons={seasons} part={filter.part} boxes={boxes ? carHref({ season, view: "boxes" }) : undefined} />
        <PitBoard numbers={numbers} season={season} />
      </div>

      {perPart.size > 0 && (
        <ul className="part-links" aria-label="Changes by part of the car">
          {PARTS.filter(({ key }) => perPart.has(key)).map(({ key, label }) => (
            <li key={key}>
              <Link
                href={href({ part: filter.part === key ? undefined : key })}
                aria-current={filter.part === key ? "true" : undefined}
                scroll={false}
                style={{ "--share": perPart.get(key)! / most } as React.CSSProperties}
              >
                {label} <span>{perPart.get(key)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}

      <section aria-labelledby="list-heading" className="change-list">
        <header>
          <h2 id="list-heading">
            {scopeOf(filter) ?? `Every rule that ${begun ? "changed" : "changes"}`} in {season}
          </h2>
          <p>
            {shown.length} {shown.length === 1 ? "rule" : "rules"}: {tally(shown)}.
          </p>
          <nav className="choice" aria-label="Show">
            {[undefined, ...sections.map((s) => s.key)].map((document) => (
              <Link
                key={document ?? "all"}
                href={href({ document })}
                aria-current={!filter.part && filter.document === document ? "true" : undefined}
                scroll={false}
              >
                {document ? sectionShort(document) : "All"}
              </Link>
            ))}
          </nav>
        </header>
        {/* so long that the page above it is sent, and shown, first */}
        <Suspense>
          {chapters.map((chapter) => (
            <Chapter key={`${season}:${chapter.document}:${chapter.heading}:${chapter.open}`} chapter={chapter} />
          ))}
        </Suspense>
      </section>
    </div>
  );
}

function Chapter({ chapter: { heading, open, count, changes, moved } }: { chapter: ChangedChapter }) {
  const number = heading.split(":")[0].replace(/^article\s+/i, "").replace(/^APPENDIX/, "Appendix");
  return (
    <details className="chapter" open={open}>
      <summary>
        <span>
          <span className="article-id">{number}</span> {chapterName(heading)}
        </span>
        <span className="count">{count}</span>
      </summary>
      {changes.map((change) => (
        <Change key={change.entry.id + change.season.kind} change={change} />
      ))}
      {moved.length > 0 && (
        <section className="moved">
          <h3>The same words under another number</h3>
          <ul>
            {moved.map(({ entry, before }) => (
              <li key={entry.id}>
                <Link href={entryHref(entry.id)}>
                  <span className="article-id">
                    {before} → {entry.article_id}
                  </span>
                  <span>{entry.lead || entry.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </details>
  );
}

function Change({ change: { entry, before, season, excerpts, more } }: { change: ChangedEntry }) {
  // A text that comes back is an article's page, opened on the later season. One that is the rule
  // by now opens as it stands, unless what changed is what was asked for.
  const query = season.kind === "restored" ? `?season=${season.year}` : season.year <= SEASON && season.kind === "amended" ? "?compare=yes" : "";
  const href = entryHref(entry.id) + query;
  const merged = season.merged_into;
  return (
    <article className="change">
      <header>
        <h3>
          <Link href={href}>
            <span className="article-id">
              {before && `${before} → `}
              {entry.article_id}
            </span>{" "}
            {entry.title && (entry.title === entry.title.toUpperCase() ? chapterName(entry.title) : entry.title)}
          </Link>
        </h3>
        <p>
          {season.kind === "new" && <span className="badge future">New</span>}
          {season.kind === "removed" && <span className="badge gone">Removed</span>}
          {season.kind === "restored" && <span className="badge current">Earlier text returns</span>}
          {season.until === season.year && <span className="badge future">{season.year} only</span>}
        </p>
      </header>
      {excerpts?.map((words, i) => <p key={i}>{words.map(excerpt)}</p>)}
      {merged && (
        <p className="more">
          What it says is now in <Link href={entryHref(merged)}>Art. {merged.split(":")[1].split("@")[0]}</Link>.
        </p>
      )}
      {more > 0 && (
        <p className="more">
          <Link href={href}>
            See {more} more {more === 1 ? "edit" : "edits"} in the full text
          </Link>
        </p>
      )}
    </article>
  );
}

function excerpt({ text, change }: Words, i: number) {
  if (change === "added") return <ins key={i}>{text}</ins>;
  if (change === "removed") return <del key={i}>{text}</del>;
  return text;
}
