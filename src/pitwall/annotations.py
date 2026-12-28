"""What a reader may need explained in an article: defined terms, and the articles it refers to.

Appendices B1 and C1 define about 190 terms ("Pit Lane", "TTCS", "Survival Cell"), and the rules
use them with capitals and without explanation. The text itself stays untouched: this only says
which definitions it needs.
"""

import re
from collections.abc import Mapping

from pydantic import BaseModel, Field

from pitwall.ingest.changes import season
from pitwall.ingest.models import Chunk

_OPEN, _CLOSE = "\N{LEFT DOUBLE QUOTATION MARK}", "\N{RIGHT DOUBLE QUOTATION MARK}"
# “Mule Car” (or “MC”) is ..., “Concave Curvature”, “Convex Curvature”: ...
_NAME = re.compile(rf"\s*(?:\(|,|and|or|also|\s)*{_OPEN}([^{_CLOSE}]+){_CLOSE}\)?")
_REFERENCE = re.compile(r"(?<![\w.])(?:Appendix\s+[A-F]\d+|[A-F]\d+(?:\.\d+)+)")
# Defined for one section, but ordinary words in the others ("AS AGREED", "Control Line").
_OWN_DOCUMENT_ONLY = {"AS", "Normal", "Control", "Objectives"}
_MONEY = {"financial", "pu-financial"}


class Term(BaseModel):
    entry_id: str = Field(description="The definition.")
    forms: list[str] = Field(description="How the text writes the term.")
    text: str = Field(description="The definition, word for word.")


def names(definition: str) -> list[str]:
    """Every name a definition starts with: its term, its abbreviation, or a second term."""
    found, at = [], 0
    while match := _NAME.match(definition, at):
        found.append(" ".join(match[1].split()))
        at = match.end()
    return found


def written_forms(name: str) -> list[str]:
    """'Grid Light Panel(s)' and 'Pit Lane' as a text may write them, plural included."""
    base = name.removesuffix("(s)")
    plural = base[:-1] + "ies" if re.search(r"[^aeiou]y$", base) else base + "s"
    return [base] if base.endswith("s") else [base, plural]


def applies_in(defined_in: str, document: str, form: str) -> bool:
    """Whether a section's definition holds for the text of another. Section A's hold everywhere
    (it says so). The financial sections define business words such as "Testing" and "Property"
    for themselves, and those about teams use none of the car's abbreviations ("TC")."""
    if defined_in == document:
        return True
    if form in _OWN_DOCUMENT_ONLY:
        return False
    if defined_in in _MONEY:
        return document in _MONEY
    return document != "financial" or defined_in == "general"


class Definitions:
    def __init__(self, entries: Mapping[str, tuple[Chunk, str]]) -> None:
        self._found: dict[str, list[tuple[Chunk, str, str]]] = {}  # form -> definitions
        for eid, (chunk, text) in entries.items():
            if ":" not in eid.split(":", 1)[1]:
                continue
            for name in names(text) or [chunk.title or ""]:
                for form in written_forms(name):
                    if len(form) > 1:
                        self._found.setdefault(form, []).append((chunk, eid, text))
        longest_first = sorted(self._found, key=len, reverse=True)
        pattern = "|".join(re.escape(f).replace(r"\ ", r"\s+") for f in longest_first)
        self._pattern = re.compile(rf"(?<![\w-])(?:{pattern})(?![\w-])") if pattern else None

    def used_in(self, text: str, document: str, year: int, exclude: str = "") -> list[Term]:
        """Definitions of the terms in a text, in the order they are used. The text's own
        document comes first where several define a term, then Section A; `year` picks the version
        in force."""
        if self._pattern is None:
            return []
        terms: dict[str, Term] = {}
        for match in self._pattern.finditer(text):
            form = " ".join(match[0].split())
            options = [
                d
                for d in self._found[form]
                if season(d[0]) <= year
                and not (d[0].past and year > (d[0].applies_until or year))
                and applies_in(d[0].document, document, form)
            ]
            if not options:
                continue
            _, eid, definition = max(
                options,
                key=lambda d: (
                    d[0].document == document,
                    d[0].document == "general",
                    season(d[0]),
                ),
            )
            if eid == exclude:
                continue
            term = terms.setdefault(eid, Term(entry_id=eid, forms=[], text=definition))
            if form not in term.forms:
                term.forms.append(form)
        return list(terms.values())


def reference_ids(text: str) -> list[str]:
    """Article ids a text mentions, in order: "B5.14.2", "Appendix C4". Not all of them exist:
    some are in other sections of the regulations."""
    return list(dict.fromkeys(" ".join(m[0].split()) for m in _REFERENCE.finditer(text)))
