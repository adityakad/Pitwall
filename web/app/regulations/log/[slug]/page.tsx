import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { OpenAtHash } from "@/components/OpenAtHash";
import { chapterName } from "@/lib/atlas";
import { type Changed, type Chapter, type Issue, LOG, anchorOf, chaptersOf, changesOf, issueHref, issueName, issueNumber, issueOf, longDate, neighbours, tallyOf, whereabouts } from "@/lib/log";
import { sectionName } from "@/lib/sections";

export const dynamicParams = false;
export const generateStaticParams = () => LOG.map(({ slug }) => ({ slug }));

const OPEN_BELOW = 100; // chapters start open when they hold fewer changes than this in all
type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const issue = issueOf((await params).slug);
  if (!issue) return {};
  return {
    title: `${issueName(issue)}: what changed · PitWall`,
    description: issue.before
      ? `What the FIA changed in the F1 regulations on ${longDate(issue.date)}, word by word: ${tallyOf(issue)}.`
      : `${issueName(issue)} of the F1 regulations, from ${longDate(issue.date)}.`,
  };
}

export default async function IssuePage({ params }: Props) {
  const issue = issueOf((await params).slug);
  if (!issue) notFound();
  const [changes, today] = await Promise.all([changesOf(issue), whereabouts(issue)]);
  const chapters = chaptersOf(changes);
  const before = issue.before ? issueOf(issue.before) : undefined;
  const { earlier, later } = neighbours(issue);
  const sameDay = LOG.filter((i) => i.date === issue.date && i !== issue);

  return (
    <div className="log-issue">
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
        <Link href="/regulations/log">The rulebook log</Link>
      </nav>
      <h1>
        {issue.season} {sectionName(issue.document)} <span>{issueNumber(issue)}</span>
      </h1>
      <p className="entry-meta">
        <time dateTime={issue.date}>{longDate(issue.date)}</time>
        {issue.rules && issue.pages && (
          <span>
            {issue.rules.toLocaleString("en")} rules on {issue.pages} pages
          </span>
        )}
        <a href={issue.url} target="_blank" rel="noreferrer">
          The FIA&apos;s document ↗
        </a>
      </p>

      <section aria-labelledby="list-heading" className="change-list">
        <header>
          <h2 id="list-heading">What it changed</h2>
          <p>{before ? <Summary issue={issue} before={before} /> : WHY[issue.why!]}</p>
        </header>
        <OpenAtHash />
        {chapters.map((chapter) => (
          <ChapterOf key={chapter.number} chapter={chapter} open={changes.length < OPEN_BELOW} today={today} />
        ))}
      </section>

      {sameDay.length > 0 && (
        <section aria-labelledby="same-day" className="same-day">
          <h2 id="same-day">Also from {longDate(issue.date)}</h2>
          <ul>
            {sameDay.map((other) => (
              <li key={other.slug}>
                <Link href={issueHref(other.slug)}>{issueName(other)}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <nav className="prev-next" aria-label="Neighbouring issues">
        {earlier ? (
          <Link href={issueHref(earlier.slug)} rel="prev">
            ← {earlier.season !== issue.season && `${earlier.season} `}
            {issueNumber(earlier)}
          </Link>
        ) : (
          <span />
        )}
        {later && (
          <Link href={issueHref(later.slug)} rel="next">
            {issueNumber(later)} →
          </Link>
        )}
      </nav>
    </div>
  );
}

const WHY = {
  first: "This is the earliest issue on the FIA's page, so there is nothing to compare it with.",
  numbers:
    "Its articles are numbered in another way than those of the issue beside it, so they can't be compared rule by rule. The FIA's document marks its own changes in colour.",
};

function Summary({ issue, before }: { issue: Issue; before: Issue }) {
  return (
    <>
      {tallyOf(issue)}, compared with{" "}
      <Link href={issueHref(before.slug)}>
        {before.season !== issue.season && `the ${before.season} rulebook, `}
        {issueNumber(before)}
      </Link>{" "}
      from {longDate(before.date)}.
    </>
  );
}

type Today = (entry: string) => string | null;

function ChapterOf({ chapter: { heading, number, changes, moved }, open, today }: { chapter: Chapter; open: boolean; today: Today }) {
  return (
    <details className="chapter" open={open}>
      <summary>
        <span>
          <span className="article-id">{number}</span> {chapterName(heading)}
        </span>
        <span className="count">{changes.length + moved.length}</span>
      </summary>
      {changes.map((change) => (
        <Change key={`${change.kind} ${change.entry}`} change={change} href={change.kind === "removed" ? null : today(change.entry)} />
      ))}
      {moved.length > 0 && (
        <section className="moved">
          <h3>The same words under another number</h3>
          <ul>
            {moved.map(({ entry, was, article, title }) => {
              const href = today(entry);
              const name = (
                <>
                  <span className="article-id">
                    {was} → {article}
                  </span>
                  <span>{title && nameOf(title)}</span>
                </>
              );
              return <li key={entry} id={anchorOf(entry)}>{href ? <Link href={href} prefetch={false}>{name}</Link> : <p>{name}</p>}</li>;
            })}
          </ul>
        </section>
      )}
    </details>
  );
}

const nameOf = (title: string) => (title === title.toUpperCase() ? chapterName(title) : title);

function Change({ change, href }: { change: Changed; href: string | null }) {
  const { kind, article, was, title, season, words = [], more } = change;
  const name = (
    <>
      <span className="article-id">
        {was && `${was} → `}
        {article}
      </span>{" "}
      {title && nameOf(title)}
    </>
  );
  return (
    <article className="change" id={kind === "removed" ? undefined : anchorOf(change.entry)}>
      <header>
        <h3>{href ? <Link href={href} prefetch={false}>{name}</Link> : name}</h3>
        <p>
          {kind === "new" && <span className="badge future">New</span>}
          {kind === "removed" && <span className="badge gone">Removed</span>}
          {season && <span className="badge future">For {season}</span>}
        </p>
      </header>
      <p>{words.map(({ text, change: what }, i) => [i > 0 && " ", what === "added" ? <ins key={i}>{text}</ins> : what === "removed" ? <del key={i}>{text}</del> : text])}</p>
      {more && <p className="more">And {more} more {more === 1 ? "edit" : "edits"} in this rule.</p>}
    </article>
  );
}
