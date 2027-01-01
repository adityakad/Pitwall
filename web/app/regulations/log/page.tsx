import type { Metadata } from "next";
import Link from "next/link";
import { Replay } from "@/components/Replay";
import { chapterName } from "@/lib/atlas";
import { lastCheck, momentOf } from "@/lib/checks";
import { type Day, type Issue, LOG, changedRules, daysOf, issueHref, issueNumber, longDate, shortDate, storyOf, tallyOf } from "@/lib/log";
import { entryHref } from "@/lib/regulations";
import { type Track, idNow, pack, rulesNow } from "@/lib/replay";
import type { RawRulebook } from "@/lib/rulebook";
import { NEWEST } from "@/lib/season";
import { sectionOf, sectionShort } from "@/lib/sections";
import { tracksOf } from "@/lib/tracks";
import data from "@/public/rulebook.json";

const { sections } = data as unknown as RawRulebook;
const days = daysOf(LOG);
const compared = LOG.filter((i) => i.before);
const changes = compared.reduce((sum, i) => sum + changedRules(i), 0);
const tracks = new Map(sections.map((s) => [s.key, tracksOf(s, days)]));
const MOST = 8; // rules listed that changed most often

export const metadata: Metadata = {
  title: "The rulebook log · PitWall",
  description: `All ${LOG.length} issues of the F1 regulations since ${longDate(days[0].date)}, and what each one changed, word by word.`,
  alternates: { types: { "application/atom+xml": "/regulations/log/feed.xml" } },
};
export const revalidate = 3600; // for the time of the last check

export default async function LogPage() {
  const checked = await lastCheck();
  return (
    <div className="rule-log">
      <nav className="breadcrumbs" aria-label="Breadcrumb">
        <Link href="/regulations">Regulations</Link>
      </nav>
      <h1>The rulebook log</h1>
      <p className="lede">
        The FIA has put out {LOG.length} issues of the F1 rulebooks since {longDate(days[0].date)}. PitWall compares each one
        with the issue before it, word by word, and has found {changes.toLocaleString("en")} changes to the rules.
      </p>
      <p className="last-check">
        <i aria-hidden="true" />
        <span>
          {checked ? (
            <>
              PitWall last looked at the FIA&apos;s page on <time dateTime={checked.toISOString()}>{momentOf(checked)}</time>. It looks
              every day.
            </>
          ) : (
            "PitWall looks at the FIA's page every day."
          )}{" "}
          A new issue is added here once its update has been tested and approved.
        </span>
      </p>

      <Replay
        season={NEWEST}
        days={days.map(({ date, issues, rules }) => ({
          date: longDate(date),
          short: shortDate(date),
          year: date.slice(0, 4),
          rules,
          issues: issues.map((i) => ({
            slug: i.slug,
            name: `${sectionShort(i.document)} ${i.season}, ${issueNumber(i)}`,
            rules: i.before ? changedRules(i) : null,
          })),
        }))}
        sections={sections.map((s) => ({ letter: s.letter, name: sectionShort(s.key), tracks: pack(tracks.get(s.key)!) }))}
      />

      <Restless />

      <section aria-labelledby="days-heading" className="log-list">
        <header>
          <h2 id="days-heading">Every issue, newest first</h2>
          <p>
            <a href="/regulations/log/feed.xml">Follow it in a feed reader</a>
          </p>
        </header>
        <ol>
          {[...days].reverse().map((day) => (
            <DayOf key={day.date} day={day} />
          ))}
        </ol>
      </section>
    </div>
  );
}

/** The rules that were reworded on the most days. */
function Restless() {
  const found = sections
    .flatMap((s) => rulesNow(s).map((rule, i) => ({ rule, track: tracks.get(s.key)![i] })))
    .sort((a, b) => b.track.on.length - a.track.on.length)
    .slice(0, MOST);
  return (
    <section aria-labelledby="restless-heading" className="restless">
      <h2 id="restless-heading">The rules that change most often</h2>
      <ol>
        {found.map(({ rule, track }) => {
          const id = idNow(rule);
          const [, article, term] = id.split(":");
          const name = rule[1] === rule[1].toUpperCase() ? chapterName(rule[1]) : rule[1];
          return (
            <li key={id}>
              <Link href={entryHref(id)}>
                <span className="article-id">{term ? "Definition" : article.split("@")[0]}</span> <span>{name}</span>
              </Link>
              <Barcode track={track} />
              <small>{track.on.length} times</small>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** The days as a row of lines, with the ones a rule changed on standing out. */
function Barcode({ track }: { track: Track }) {
  return (
    <span className="barcode" aria-hidden="true">
      {days.map(({ date }, day) => (
        <i key={date} className={track.on.includes(day) ? "on" : undefined} />
      ))}
    </span>
  );
}

function DayOf({ day: { date, issues, rules } }: { day: Day }) {
  return (
    <li id={date}>
      <h3>
        <time dateTime={date}>{longDate(date)}</time>
        <small>{rules > 0 && `${rules.toLocaleString("en")} ${rules === 1 ? "rule" : "rules"} changed`}</small>
      </h3>
      <ul>
        {issues.map((issue) => (
          <IssueLine key={issue.slug} issue={issue} />
        ))}
      </ul>
    </li>
  );
}

function IssueLine({ issue }: { issue: Issue }) {
  const { document, season } = issue;
  return (
    <li>
      <Link href={issueHref(issue.slug)} prefetch={false}>
        <span className="letter" aria-hidden="true">
          {sectionOf(document)!.letter}
        </span>
        <strong>
          {sectionShort(document)} {season}
          <span>, {issueNumber(issue)}</span>
        </strong>
        <span>{issue.before ? tallyOf(issue) : issue.why === "numbers" ? "Its articles were numbered in another way" : "The first issue"}</span>
      </Link>
    </li>
  );
}
