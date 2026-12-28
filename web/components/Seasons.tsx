import Link from "next/link";
import { type Season, entryHref, seasonHref, seasonNote } from "@/lib/regulations";
import { SEASON, when } from "@/lib/season";

/** The article through the seasons, as tabs on top of its text. */
export function Seasons({ seasons, shown }: { seasons: Season[]; shown: number }) {
  const gone = seasons.find((s) => s.kind === "removed");
  return (
    <nav className="seasons" aria-label="Seasons">
      <ol>
        {seasons[0].kind === "new" && (
          <li className="none">
            <span>
              <strong>{seasons[0].year - 1}</strong>
              <small>not in the rules</small>
            </span>
          </li>
        )}
        {seasons.map((season, i) =>
          season === gone ? (
            <li key={season.year} className="none">
              <span>
                <strong>{years(season)}</strong>
                <small>{season.merged_into ? "part of another article" : "no longer a rule"}</small>
              </span>
            </li>
          ) : (
            <li key={season.year} className={when(season.year, season.until) === "later" ? "later" : undefined}>
              <Link
                href={seasonHref(season, seasons)}
                aria-current={i === shown ? "page" : undefined}
                scroll={false}
              >
                <strong>{years(season)}</strong>
                <small>{seasonNote(season, seasons)}</small>
              </Link>
            </li>
          ),
        )}
      </ol>
      {gone?.merged_into && (
        <p>
          {gone.year > SEASON ? "From" : "Since"} {gone.year}, Art. {gone.merged_into.split(":")[1].split("@")[0]} says this.{" "}
          <Link href={entryHref(gone.merged_into)}>Read it</Link>
        </p>
      )}
    </nav>
  );
}

function years({ year, until }: Season): string {
  if (!until) return `${year} on`;
  return until === year ? String(year) : `${year}–${until}`;
}
