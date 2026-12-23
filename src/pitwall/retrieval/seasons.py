"""Which rules a question is searched in: those in force in the season it asks about.

Next season's rulebook is stored next to this season's, and most changed articles read almost the
same in both. Searching all of it at once made the results worse: two versions of a rule took two
places, word search preferred one and meaning search the other so that neither got the credit of
both, and every repeated word counted as less rare. Searching one season's rules ranks them as if
the others weren't there.

The other versions aren't lost: the answer step puts every other season's text next to the article
it belongs to (see pitwall.answer.context).
"""

import re
from collections import defaultdict
from collections.abc import Iterable

from pitwall.ingest.changes import family_of, season
from pitwall.ingest.models import Chunk

_YEAR = re.compile(r"\b20[2-9]\d\b")
_NEXT_YEAR = re.compile(r"\bnext (?:year|season|championship)\b", re.IGNORECASE)
_IN_YEAR = re.compile(
    r"\s*\b(?:(?:in|for|from|by|until|during|since) )?(?:the )?"
    r"(?:20[2-9]\d|next (?:year|season|championship))\b",
    re.IGNORECASE,
)
_ABOUT_CHANGES = re.compile(r"\b(?:chang|new\b|differ|updat|amend)", re.IGNORECASE)


def years_asked(question: str, now: int) -> list[int]:
    years = {int(year) for year in _YEAR.findall(question)}
    return sorted(years | {now + 1} if _NEXT_YEAR.search(question) else years)


def in_force(chunk: Chunk, year: int) -> bool:
    return season(chunk) <= year <= (chunk.applies_until or year)


class Seasons:
    def __init__(self, chunks: Iterable[Chunk]) -> None:
        self._articles: dict[str, list[Chunk]] = defaultdict(list)
        for chunk in chunks:
            self._articles[family_of(chunk)].append(chunk)
        self._years = sorted({season(c) for parts in self._articles.values() for c in parts})
        self._rules: dict[int, frozenset[str]] = {}

    def asked(self, question: str) -> int:
        """The season a question is about: this one, unless it names a later one."""
        if not self._years:
            return 0
        now = self._years[0]
        wanted = max(years_asked(question, now), default=now)
        return max((y for y in self._years if y <= wanted), default=now)

    def rules(self, year: int) -> frozenset[str]:
        """Chunk ids to search for a season. An article without any text in force then is kept
        too: that a rule is new next year, or gone, can be the answer."""
        if year not in self._rules:
            self._rules[year] = frozenset(
                chunk.chunk_id
                for parts in self._articles.values()
                for chunk in ([c for c in parts if in_force(c, year)] or parts)
            )
        return self._rules[year]


def without_years(question: str) -> str:
    """ "How long are races in 2027?" -> "How long are races?" The year picks the rules to search,
    and only says something about their content in "What changes in 2027?"."""
    if _ABOUT_CHANGES.search(question):
        return question
    return _IN_YEAR.sub("", question).strip() or question
