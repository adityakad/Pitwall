import Link from "next/link";
import { type Season, seasonHref, seasonNote } from "@/lib/regulations";

/** The article through the seasons, as tabs on top of its text. */
export function Seasons({ seasons, shown, firstYear }: { seasons: Season[]; shown: number; firstYear: number }) {
  return (
    <nav className="seasons" aria-label="Seasons">
      <ol>
        {seasons[0].kind === "new" && (
          <li className="none">
            <span>
              <strong>{firstYear}</strong>
              <small>not in the rules</small>
            </span>
          </li>
        )}
        {seasons.map((season, i) => (
          <li key={season.year} className={season.kind === "current" ? undefined : "later"}>
            <Link
              href={seasonHref(season, seasons)}
              aria-current={i === shown ? "page" : undefined}
              scroll={false}
            >
              <strong>{years(season)}</strong>
              <small>{seasonNote(season, seasons)}</small>
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}

function years({ year, until }: Season): string {
  if (!until) return `${year} on`;
  return until === year ? String(year) : `${year}–${until}`;
}
