"""Which rules a question is searched in: those in force in the season it asks about.

Another season's rulebook is stored next to this season's, and most changed articles read almost the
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

from pitwall.ingest.changes import current_season, family_of, season
from pitwall.ingest.models import Chunk

_YEAR = re.compile(r"\b20[2-9]\d\b")
_NEXT_YEAR = re.compile(r"\bnext (?:year|season|championship)\b", re.IGNORECASE)
_LAST_YEAR = re.compile(r"\blast (?:year|season|championship)\b", re.IGNORECASE)
_IN_YEAR = re.compile(
    r"\s*\b(?:(?:in|for|from|by|until|during|since) )?(?:the )?"
    r"(?:20[2-9]\d|(?:next|last) (?:year|season|championship))\b",
    re.IGNORECASE,
)
_THIS_YEAR = re.compile(r"\bthis (?:year|season|championship)\b", re.IGNORECASE)
_ABOUT_CHANGES = re.compile(r"\b(?:chang|new\b|differ|updat|amend)", re.IGNORECASE)
# "Are races shorter in 2027?", but not "Can a driver use more than three engines in 2027?"
_COMPARED = re.compile(
    r"\b(?:(?<!one )more|less|fewer|longer|shorter|higher|lower|bigger|smaller|wider|narrower|"
    r"heavier|lighter|faster|slower|stricter|easier|harder|cheaper|earlier)\b(?! than)",
    re.IGNORECASE,
)
# "What changed this year?", "Is the rain hazard still a thing?", "Did it use to be longer?", but
# not "How often may a team test its previous cars?"
_SINCE_BEFORE = re.compile(
    r"\b(?:chang|differ|updat|amend)\w* (?:this|for|since|from|compared)\b|"
    r"\bwhat(?:'s| is| has| have)? (?:\w+ )?(?:new|chang\w+|differ\w+)\b|"
    r"\b(?:used? to be|previously|previous (?:year|season|rule)s?|compared (?:to|with)|"
    r"any ?more|no longer|still)\b",
    re.IGNORECASE,
)


def years_asked(question: str, now: int) -> list[int]:
    years = {int(year) for year in _YEAR.findall(question)}
    years |= {now + 1} if _NEXT_YEAR.search(question) else set()
    return sorted(years | {now - 1} if _LAST_YEAR.search(question) else years)


def asks_about_the_past(question: str, now: int) -> bool:
    """Whether the rules of the season before belong in the answer: it is asked about by its year,
    or what is different now."""
    years = years_asked(question, now)
    if any(year < now for year in years) or _SINCE_BEFORE.search(question):
        return True
    if now not in years and not _THIS_YEAR.search(question):
        return False
    return bool(_ABOUT_CHANGES.search(question) or _COMPARED.search(question))


def in_force(chunk: Chunk, year: int) -> bool:
    return season(chunk) <= year <= (chunk.applies_until or year)


class Seasons:
    def __init__(self, chunks: Iterable[Chunk]) -> None:
        self._articles: dict[str, list[Chunk]] = defaultdict(list)
        for chunk in chunks:
            self._articles[family_of(chunk)].append(chunk)
        chunks = [c for parts in self._articles.values() for c in parts]
        self._now = current_season(chunks)
        self._years = sorted({self._now, *(season(c) for c in chunks)})
        self._rules: dict[int, frozenset[str]] = {}

    def asked(self, question: str) -> int:
        """The season a question is about: this one, unless it names another."""
        wanted = max(years_asked(question, self._now), default=self._now)
        return max((y for y in self._years if y <= wanted), default=self._now)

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
