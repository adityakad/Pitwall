import type { Metadata } from "next";
import Link from "next/link";
import { RuleWall } from "@/components/RuleWall";
import { SearchForm } from "@/components/SearchForm";
import { chapterName } from "@/lib/atlas";
import { LOG } from "@/lib/log";
import { type RawChapter, type RawRulebook, chapterHref, countStates, stateOf } from "@/lib/rulebook";
import { sectionHref } from "@/lib/regulations";
import { SEASON } from "@/lib/season";
import { sectionOf, sectionShort } from "@/lib/sections";
import data from "@/public/rulebook.json";

const { sections } = data as unknown as RawRulebook;
const chapters = sections.flatMap((s) => s.chapters);
const counts = countStates(chapters);
const total = Object.values(counts).reduce((a, b) => a + b);
const seasons = sections[0].books.map((b) => b.season);
const [, next] = seasons;
const begun = SEASON >= next; // then it isn't what changes, but what has

export const metadata: Metadata = {
  title: "Regulations · PitWall",
  description: `All six sections of the FIA Formula 1 Regulations at a glance: ${total.toLocaleString("en")} rules, and what ${begun ? "changed in " : ""}${next}${begun ? "" : " changes"}.`,
};

export default function RegulationsHome() {
  return (
    <>
      <h1>The whole rulebook</h1>
      <p className="lede">
        Six sections, {total.toLocaleString("en")} rules, one block for each.{" "}
        <span className="with-mouse">Point at a block to see which rule it is.</span> Pick a chapter to read it.
      </p>
      <SearchForm />
      <nav className="section-nav" aria-label="Sections">
        {sections.map(({ key, letter, chapters: own }) => {
          const { same, ...changes } = countStates(own);
          const changed = Object.values(changes).reduce((a, b) => a + b);
          return (
            <a key={key} href={`#section-${letter}`}>
              <strong>{letter}</strong> <span>{sectionShort(key)}</span>
              <small>
                {(same + changed).toLocaleString("en")} rules, {changed || "none"} {begun ? "changed" : changed === 1 ? "changes" : "change"}
              </small>
            </a>
          );
        })}
      </nav>
      <RuleWall next={next} counts={counts}>
        {sections.map((section) => (
          <Section key={section.key} section={section} />
        ))}
      </RuleWall>
      <Link href="/regulations/changes" className="changes-link">
        <strong>See what {begun ? "changed" : "changes"} in {next}</strong>
        <span>Every rule compared with the season before, word by word</span>
      </Link>
      <Link href="/regulations/log" className="changes-link log-link">
        <strong>See how the rulebook got here</strong>
        <span>Every issue the FIA has put out since {LOG[0].date.slice(0, 4)}, and what it changed</span>
      </Link>
    </>
  );
}

function Section({ section: { key, letter, books, chapters: own } }: { section: RawRulebook["sections"][number] }) {
  const { name, about } = sectionOf(key)!;
  return (
    <section className="wall-section" aria-labelledby={`section-${letter}`}>
      <header>
        <span className="wall-letter" aria-hidden>
          {letter}
        </span>
        <div>
          <h2 id={`section-${letter}`}>
            <Link href={`/regulations/${key}`}>
              <span className="visually-hidden">Section {letter}: </span>
              {name}
            </Link>
          </h2>
          <p>{about}</p>
          <ul className="wall-books">
            {books.map(({ season, issue, pdf }) => (
              <li key={season}>
                <Link href={sectionHref(key, season)}>
                  <strong>{season}</strong> {issue}
                </Link>
                {pdf && (
                  <a href={pdf} target="_blank" rel="noreferrer" aria-label={`Official PDF of the ${name}, ${season}`}>
                    PDF ↗
                  </a>
                )}
              </li>
            ))}
          </ul>
        </div>
      </header>
      <ul className="wall-chapters">
        {own.map((chapter) => (
          <Chapter key={chapter.id} document={key} chapter={chapter} />
        ))}
      </ul>
    </section>
  );
}

/** Blocks fill a few rows, more of them the longer the chapter, so that small ones stay readable. */
const columns = (rules: number) => Math.ceil(rules / (rules <= 12 ? 1 : rules <= 40 ? 2 : rules <= 90 ? 3 : 4));

function Chapter({ document, chapter }: { document: string; chapter: RawChapter }) {
  const { id, heading, rules } = chapter;
  const { same, ...changes } = countStates([chapter]);
  const changed = Object.values(changes).reduce((a, b) => a + b);
  // plain markup: a few thousand elements would cost far more as components
  const blocks = rules.map((rule) => (stateOf(rule) === "same" ? "<i></i>" : `<i class="${stateOf(rule)}"></i>`)).join("");
  const at = chapters.indexOf(chapter);
  return (
    <li style={{ "--columns": columns(rules.length), "--at": at } as React.CSSProperties}>
      <Link href={chapterHref(document, chapter, seasons)} data-chapter={`${document}:${id}`} prefetch={false}>
        <span className="cells" aria-hidden dangerouslySetInnerHTML={{ __html: blocks }} />
        <span className="wall-label">
          <span className="article-id">{id}</span> {chapterName(heading)}
          <span className="visually-hidden">
            : {rules.length} {rules.length === 1 ? "rule" : "rules"}
            {changed > 0 && `, ${changed} of them different in ${next}`}
          </span>
        </span>
      </Link>
    </li>
  );
}
