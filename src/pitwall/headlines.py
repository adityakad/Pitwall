"""The numbers people know, season by season: race distance, engine power, turbo pressure...

Which numbers to show is chosen by hand. Their values are read from the text of each season's
rule, so a new issue can't leave an old number on the page: one that isn't found is left out,
and a test fails.
"""

import re
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field

from pitwall.library import Library


class _Pick(NamedTuple):
    rule: str
    label: str
    limit: Literal["at least", "at most"]
    unit: str
    pattern: str  # the first group is the number


_PICKS = (
    _Pick(
        *("sporting:B2.5.2", "Race distance", "at least", "km"),
        r"laps which exceed a distance of (\d+) ?km",
    ),
    _Pick(
        *("technical:C5.2.7", "Electric motor power", "at most", "kW"),
        r"DC power of the ERS-K may not exceed (\d+) ?kW",
    ),
    _Pick(
        *("technical:C5.2.9", "Battery charge in use", "at most", "MJ"),
        r"state of charge of the ES may not exceed (?:/ )?([\d.]+) ?MJ",
    ),
    _Pick(
        *("technical:C5.2.3", "Fuel energy flow", "at most", "MJ/h"),
        r"Fuel energy flow must not exceed (\d+) ?MJ/h",
    ),
    _Pick(
        *("technical:C5.3.2", "Turbo air pressure", "at most", "bar"),
        r"intake air pressure must be less than ([\d.]+) ?barA",
    ),
    _Pick(
        *("technical:C5.5.2", "Power unit mass", "at least", "kg"),
        r"mass of the PU must be a minimum of (\d+) ?kg",
    ),
    _Pick(
        *("technical:C3.10.10", "Front wing switches in", "at most", "ms"),
        r"transition time between the two fixed positions that does not exceed (\d+) ?ms",
    ),
    _Pick(
        *("sporting:B9.5.3", "First curfew, exceptions", "at most", ""),
        r"Restricted Period One: \w+ \((\d+)\) exceptions",
    ),
)


class Value(BaseModel):
    year: int
    value: str
    entry_id: str = Field(description="The rule in force that season.")


class Headline(BaseModel):
    label: str
    limit: Literal["at least", "at most"]
    unit: str
    article_id: str
    values: list[Value] = Field(description="One per season, also when it stays the same.")


def headlines(library: Library) -> list[Headline]:
    """The numbers that change in a later season, with their value in every season up to the last
    in which one of them changes."""
    entries = [(pick, entry) for pick in _PICKS if (entry := library.entry(pick.rule))]
    years = sorted({season.year for _, entry in entries for season in entry.seasons[1:]})
    found = []
    for pick, entry in entries:
        values = []
        for year in (entry.seasons[0].year, *years):
            rule = [s for s in entry.seasons if s.year <= year][-1]
            text = " ".join(library.text(rule.entry_id).split())
            if match := re.search(pick.pattern, text):
                value = match[1].removesuffix(".0")
                values.append(Value(year=year, value=value, entry_id=rule.entry_id))
        if len(values) == len(years) + 1 and len({v.value for v in values}) > 1:
            found.append(
                Headline(
                    label=pick.label,
                    limit=pick.limit,
                    unit=pick.unit,
                    article_id=entry.article_id,
                    values=values,
                )
            )
    return found
