"""An article's edits in a few lines: each with the words around it, for a list of changes."""

import re
from typing import Literal

from pydantic import BaseModel

from pitwall.ingest.models import Edit

EXCERPTS = 2  # shown per article
CONTEXT = 70  # characters of unchanged text on either side
LONGEST = 160  # characters of one added or removed passage

_TABLE = re.compile(r"\|(?:-{3,}\|)+|\|")


class Words(BaseModel):
    """A run of text: unchanged, or only in one of the two versions."""

    text: str
    change: Literal["added", "removed"] | None = None


def plain(text: str) -> str:
    """On one line, without the bars of table rows."""
    return re.sub(r"\s+", " ", _TABLE.sub(" ", text))


def _short(text: str) -> str:
    text = plain(text).strip()
    return text if len(text) <= LONGEST else text[:LONGEST].rsplit(" ", 1)[0] + " …"


def _before(text: str) -> str:
    """The last words of a passage."""
    if len(text) <= CONTEXT:
        return text
    cut = text[-CONTEXT:]
    return "… " + (cut.split(" ", 1)[1] if " " in cut.strip() else cut).lstrip()


def _after(text: str) -> str:
    if len(text) <= CONTEXT:
        return text
    cut = text[:CONTEXT]
    return (cut.rsplit(" ", 1)[0] if " " in cut.strip() else cut).rstrip() + " …"


def excerpts(text: str, edits: list[Edit], start: int = 0) -> tuple[list[list[Words]], int]:
    """The first edits with their surroundings, and how many edits are left out. `start`: where
    the rule begins, after its number and heading."""
    solid = [i for i, ch in enumerate(text) if not ch.isspace()]
    places = []  # (from, to, what stood there)
    for edit in edits:
        begin = solid[edit.at] if edit.at < len(solid) else len(text)
        end = solid[edit.at + edit.added - 1] + 1 if edit.added else begin
        places.append((begin, end, edit.removed))

    groups: list[list[tuple[int, int, str]]] = []
    for place in places:  # edits close together are shown as one passage
        if groups and place[0] - groups[-1][-1][1] <= CONTEXT:
            groups[-1].append(place)
        else:
            groups.append([place])

    out = []
    for group in groups[:EXCERPTS]:
        first, last = group[0][0], group[-1][1]
        words = [Words(text=_before(plain(text[start:first]).lstrip()))]
        for i, (begin, end, removed) in enumerate(group):
            if i:
                words.append(Words(text=plain(text[group[i - 1][1] : begin])))
            if removed.strip():
                # what follows is printed right after it, with nothing in its place
                gap = " " if end == begin and text[begin : begin + 1].isalnum() else ""
                words.append(Words(text=_short(removed) + gap, change="removed"))
            if end > begin:
                words.append(Words(text=_short(text[begin:end]), change="added"))
        words.append(Words(text=_after(plain(text[last:]).rstrip())))
        out.append([w for w in words if w.text.strip()])
    return out, sum(len(group) for group in groups[EXCERPTS:])
