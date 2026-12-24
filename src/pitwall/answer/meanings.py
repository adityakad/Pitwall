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

from pitwall.annotations import Definitions, names
from pitwall.ingest.changes import season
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

_SHORT = re.compile(r"(?=(?:.*[A-Z]){2})[A-Z][A-Z-]+")  # TTCS, MGU-K
# "Total Time Classified Sessions include, but are not limited to, the Sprint session and ..."
_SUCH_AS = re.compile(r"\binclude, but are not limited to, ([^.]+)\.")


def _abbreviation(chunk: Chunk) -> tuple[str, str] | None:
    """“Total Time Classified Session” (or “TTCS”) is ... -> its short and its full name."""
    found = names(chunk.text)
    if len(found) < 2 or not _SHORT.fullmatch(found[1]) or _SHORT.fullmatch(found[0]):
        return None
    such_as = _SUCH_AS.search(" ".join(chunk.text.split()))
    return found[1], found[0] + (f" (such as {such_as[1]})" if such_as else "")


def _tells(chunk: Chunk, name: str = "") -> bool:
    text = " ".join(chunk.text.split()).replace(chunk.article_id, "").replace(name, "")
    whole = chunk.total_parts == 1 and len(text) <= MAX_CHARS
    return whole and bool(_NUMBER.search(_NAMES.sub("", text)))


class Meanings:
    def __init__(self, chunks: Iterable[Chunk] = ()) -> None:
        chunks = list(chunks)
        by_id = {entry_id(c): c for c in chunks}
        self._said_in: dict[str, Chunk] = {}  # definition -> the text that says what it means
        for eid, chunk in by_id.items():
            if ":" not in eid.partition(":")[2]:
                continue
            said_in = chunk
            if elsewhere := _ELSEWHERE.search(" ".join(chunk.text.split())):
                article = f"{chunk.document}:{elsewhere[1]}"
                said_in = by_id.get(f"{article}@{chunk.applies_from}") or by_id.get(article)
            if said_in is not None and _tells(said_in, chunk.title or ""):
                self._said_in[eid] = said_in
        self._definitions = Definitions({eid: (by_id[eid], "") for eid in self._said_in})
        short = {eid: a for eid, c in by_id.items() if (a := _abbreviation(c))}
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

    def _used_in(self, chunk: Chunk) -> dict[str, str]:
        used = self._definitions.used_in(
            chunk.text, chunk.document, season(chunk), exclude=entry_id(chunk)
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
        used = self._abbreviations.used_in(chunk.text, chunk.document, season(chunk))
        return {term.forms[0]: self._short[term.entry_id] for term in used}
