import Link from "next/link";
import { Fragment } from "react";
import { type Headline, entryHref } from "@/lib/regulations";

/** The numbers people know, season by season, on the board a team holds out to its driver. */
export function PitBoard({ numbers, season }: { numbers: Headline[]; season: number }) {
  if (!numbers.length) return null;
  const years = numbers[0].values.map((v) => v.year);
  return (
    <div className="pit-board" key={season}>
      <table>
        <caption className="visually-hidden">Numbers that change, by season</caption>
        <thead>
          <tr>
            <td />
            {years.map((year) => (
              <th key={year} scope="col" className={year === season ? "now" : undefined}>
                {year}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {numbers.map(({ label, limit, unit, article_id, values }, row) => (
            <tr key={label}>
              <th scope="row">
                <Link href={entryHref(values.find((v) => v.year === season)?.entry_id ?? values[0].entry_id)} title={`Art. ${article_id}`}>
                  {label}
                </Link>
                <small>
                  {limit}
                  {unit && `, ${unit}`}
                </small>
              </th>
              {values.map(({ year, value }, i) => {
                const was = values[i - 1]?.value;
                const changed = was !== undefined && was !== value;
                return (
                  <td key={year} className={[year === season && "now", !changed && i > 0 && "same"].filter(Boolean).join(" ") || undefined}>
                    {changed && year === season ? (
                      <span className="flip" style={{ "--row": row } as React.CSSProperties}>
                        <span aria-hidden="true">{was}</span>
                        <strong>{value}</strong>
                      </span>
                    ) : (
                      <Fragment>{value}</Fragment>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
