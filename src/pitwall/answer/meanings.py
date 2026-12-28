"""What a rule's own words mean: its terms and its abbreviations.

Some definitions hold part of an answer: "by the Full Year Reporting Deadline" is 31 March.

The rulebook puts some dates, amounts and percentages in a definition, not in the rule that uses
it. Search finds the rule, and an answer from the rule alone repeats the term. So the model also
reads what such a term means, but only when that says something with a number in it, and only for
terms few rules use: "Power Unit Manufacturer" needs no explaining.

Abbreviations are given by name. Without that the model made one up: it called a TTCS a "Timed
Track Competition Session", and nothing in its quotes could show that this was wrong.
"""

import re
from collections import Counter
from collections.abc import Iterable

from pitwall.abbreviations import abbreviation
from pitwall.annotations import Definitions
from pitwall.ingest.changes import current_season
from pitwall.ingest.models import Chunk
from pitwall.library import entry_id

MAX_CHARS = 700
MAX_USES = 10  # rules that use the term

# "Article D10.3.3", "Articles 8 and 9", "IAS 16", "Formula 1": numbers that are only names
_NAMES = re.compile(
    r"\b(?:Articles?|Appendix|Appendices|Sections?|IAS|Formula)\s+[\w.]+(?:(?:,| and| or) [\w.]+)*"
)
_NUMBER = re.compile(r"(?<![\w.+-])\d")
# "Material Overspend Breach" has the meaning set out in Article D10.3.3.
_ELSEWHERE = re.compile(r"has the meaning [\w\s]+ in Article ([A-F]\d+(?:\.\d+)+)")

# "Total Time Classified Sessions include, but are not limited to, the Sprint session and ..."
_SUCH_AS = re.compile(r"\binclude, but are not limited to, ([^.]+)\.")


def _named(chunk: Chunk) -> tuple[str, str] | None:
    """An abbreviation and its full name, with the examples the definition gives."""
    if not (found := abbreviation(chunk)):
        return None
    short, name = found
    such_as = _SUCH_AS.search(" ".join(chunk.text.split()))
    return short, name + (f" (such as {such_as[1]})" if such_as else "")


def _tells(chunk: Chunk, name: str = "") -> bool:
    text = " ".join(chunk.text.split()).replace(chunk.article_id, "").replace(name, "")
    whole = chunk.total_parts == 1 and len(text) <= MAX_CHARS
    return whole and bool(_NUMBER.search(_NAMES.sub("", text)))


class Meanings:
    def __init__(self, chunks: Iterable[Chunk] = ()) -> None:
        chunks = list(chunks)
        self._now = current_season(chunks)
        by_id = {entry_id(c): c for c in chunks}
        articles = {(c.document, c.article_id, c.applies_from): c for c in by_id.values()}
        self._said_in: dict[str, Chunk] = {}  # definition -> the text that says what it means
        for eid, chunk in by_id.items():
            if ":" not in eid.partition(":")[2]:
                continue
            said_in = chunk
            if elsewhere := _ELSEWHERE.search(" ".join(chunk.text.split())):
                article = (chunk.document, elsewhere[1])
                said_in = articles.get((*article, chunk.applies_from))
                said_in = said_in or articles.get((*article, None))
            if said_in is not None and _tells(said_in, chunk.title or ""):
                self._said_in[eid] = said_in
        self._definitions = Definitions({eid: (by_id[eid], "") for eid in self._said_in})
        short = {eid: a for eid, c in by_id.items() if (a := _named(c))}
        self._short = {eid: name for eid, (_, name) in short.items()}
        self._abbreviations = Definitions(
            {
                eid: (
                    by_id[eid],
                    f"\N{LEFT DOUBLE QUOTATION MARK}{abbreviation}\N{RIGHT DOUBLE QUOTATION MARK}",
                )
                for eid, (abbreviation, _) in short.items()
            }
        )
        uses = Counter(eid for c in chunks for eid in self._used_in(c))
        self._rare = {eid for eid in self._said_in if uses[eid] <= MAX_USES}

    def _year(self, chunk: Chunk) -> int:
        """The season whose definitions a text goes by."""
        return chunk.applies_from or self._now

    def _used_in(self, chunk: Chunk) -> dict[str, str]:
        used = self._definitions.used_in(
            chunk.text, chunk.document, self._year(chunk), exclude=entry_id(chunk)
        )
        return {term.entry_id: term.forms[0] for term in used}

    def of(self, chunk: Chunk) -> dict[str, Chunk]:
        """What the text's terms mean, in the order it uses them: term -> where that is said."""
        return {
            form: self._said_in[eid]
            for eid, form in self._used_in(chunk).items()
            if eid in self._rare
        }

    def abbreviations(self, chunk: Chunk) -> dict[str, str]:
        """{'TTCS': 'Total Time Classified Session (such as ...)'}, for those the text uses."""
        used = self._abbreviations.used_in(chunk.text, chunk.document, self._year(chunk))
        return {term.forms[0]: self._short[term.entry_id] for term in used}
