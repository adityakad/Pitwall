"""What a new issue of a rulebook changes in the one before it, for a person to approve.

The FIA prints its edits in colour, but against an issue of its own choice, and not in a form a
program can trust. So both files are read in the same way and compared article by article, with
the matching that also compares two seasons (`pitwall.ingest.editions`).
"""

import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel

from pitwall.excerpts import Words
from pitwall.ingest.changes import REWRITTEN, edits, letters, readable
from pitwall.ingest.editions import articles_of, match
from pitwall.ingest.models import Chunk

AROUND = 6  # words of unchanged text shown on both sides of an edit
LONGEST = 80  # words of one passage: more tells whoever reads it little

# What Markdown, or GitHub, would take for something else: "@name" tells a person of that name.
_SPECIAL = re.compile(r"([\\`*_~\[\]|])")
_TABLE_MARKS = frozenset("|-")
# A tick and a cross, which some files hold as the letters that a symbol font draws them for.
_TICKS = {"ü": "✓", "û": "✗"}
_TICK = re.compile(r"(?<![^\W_])[üû](?![^\W_])")
_ENTITIES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", "@": "&#64;", "#": "&#35;"}


class Difference(BaseModel):
    kind: Literal["amended", "new", "removed", "moved"]  # "moved": only its number is another
    article_id: str  # in the new issue; the old one's, if it is removed
    was: str | None = None  # its number in the old issue, if that was another
    title: str | None = None
    entry_id: str
    before_id: str | None = None  # of the same rule in the old issue, if that was another
    chapter: str = ""  # "ARTICLE B5: RACE", "APPENDIX B1: DEFINITIONS"
    page: int
    season: int | None = None  # for a text announced for a later season: the first it applies to
    words: list[Words] = []  # the edits with the words around them, or the whole rule

    @property
    def text(self) -> str:
        return markdown(self.words)


def plain(text: str) -> str:
    """Shown by Markdown as it stands here."""
    text = "".join(_ENTITIES.get(c, c) for c in text)
    return _SPECIAL.sub(r"\\\1", text)


def _passage(words: Sequence[str]) -> str:
    cut = [*words[:LONGEST], "…"] if len(words) > LONGEST else words
    return " ".join(cut)


def _is_bar(word: str) -> bool:
    return "|" in word and _TABLE_MARKS.issuperset(word)


def _words(article) -> list[str]:
    """Without the bars of a table: one issue has it as a table, and the next as plain lines."""
    words = (w.replace("\u2010", "-") for w in article.words if not _is_bar(w))
    return [_TICK.sub(lambda m: _TICKS[m[0]], w) if _TICK.search(w) else w for w in words]


def _without_moved_cells(
    found: list[tuple[int, int, int, int]], old: list[str], new: list[str]
) -> list[tuple[int, int, int, int]]:
    """A cell of a table is sometimes read before its neighbour, and in the next issue after it:
    gone in one place, and the same words new in another."""
    gone = {n: letters(old[i1:i2]) for n, (i1, i2, j1, j2) in enumerate(found) if j1 == j2}
    moved = set()
    for n, (i1, i2, j1, j2) in enumerate(found):
        if i1 == i2:
            words = letters(new[j1:j2])
            twin = next((m for m, text in gone.items() if text == words and m not in moved), None)
            if twin is not None:
                moved |= {n, twin}
    return [edit for n, edit in enumerate(found) if n not in moved]


def passages(old: Sequence[str], new: Sequence[str], table: bool = False) -> list[Words]:
    """The new text around each edit, with the edit marked. Empty if nothing changed."""
    old, new = list(old), list(new)
    found = edits(old, new)
    found = readable(_without_moved_cells(found, old, new) if table else found)
    if not found:
        return []
    if SequenceMatcher(None, old, new, autojunk=False).ratio() < REWRITTEN:
        return [
            Words(text=_passage(old), change="removed"),
            Words(text=_passage(new), change="added"),
        ]
    out: list[Words] = []
    shown = 0  # words of the new text that are shown already
    for number, (i1, i2, j1, j2) in enumerate(found):
        start = max(shown, j1 - AROUND)
        lead = ["…"] if start > shown else []
        out.append(Words(text=" ".join([*lead, *new[start:j1]])))
        out.append(Words(text=_passage(old[i1:i2]), change="removed"))
        out.append(Words(text=_passage(new[j1:j2]), change="added"))
        following = found[number + 1][2] if number + 1 < len(found) else len(new)
        shown = min(j2 + AROUND, following)
        out.append(Words(text=" ".join(new[j2:shown])))
    if shown < len(new):
        out.append(Words(text="…"))
    joined: list[Words] = []
    for piece in (w for w in out if w.text):
        if joined and joined[-1].change == piece.change:
            joined[-1] = Words(text=f"{joined[-1].text} {piece.text}", change=piece.change)
        else:
            joined.append(piece)
    return joined


_MARKS = {"removed": "~~{}~~", "added": "**{}**", None: "{}"}


def markdown(words: Sequence[Words]) -> str:
    """What goes struck through, what comes in bold."""
    return " ".join(_MARKS[w.change].format(plain(w.text)) for w in words)


def marked(old: Sequence[str], new: Sequence[str]) -> str:
    return markdown(passages(old, new))


def _chapter(chunk: Chunk) -> str:
    """As on the contents page: "ARTICLE C3: AERODYNAMIC COMPONENTS"."""
    if chunk.heading_path:
        return chunk.heading_path[0].strip(" :")
    return f"{chunk.article_id.upper()}: {chunk.title or ''}".rstrip(": ")


def compare(old: Sequence[Chunk], new: Sequence[Chunk]) -> list[Difference]:
    """The differences between two issues of one rulebook, in reading order. The texts that it
    announces for later seasons are compared with each other."""
    out: list[Difference] = []
    for announced in (False, True):
        before = articles_of([c for c in old if bool(c.applies_from) == announced])
        after = articles_of([c for c in new if bool(c.applies_from) == announced])
        pairs = match(before, after)
        for eid, article in after.items():
            about = {
                "article_id": article.first.article_id,
                "title": article.first.title,
                "entry_id": eid,
                "chapter": _chapter(article.first),
                "page": article.first.page_start,
                "season": article.first.applies_from,
            }
            if eid not in pairs:
                words = [Words(text=_passage(_words(article)), change="added")]
                out.append(Difference(kind="new", words=words, **about))
                continue
            about["before_id"] = pairs[eid] if pairs[eid] != eid else None
            earlier = before[pairs[eid]]
            number = earlier.first.article_id
            was = number if number != article.first.article_id else None
            table = any(map(_is_bar, [*earlier.words, *article.words]))
            if words := passages(_words(earlier), _words(article), table):
                out.append(Difference(kind="amended", was=was, words=words, **about))
            elif was:
                out.append(Difference(kind="moved", was=was, **about))
        for eid, article in before.items():
            if eid not in pairs.values():
                first = article.first
                out.append(
                    Difference(
                        kind="removed",
                        article_id=first.article_id,
                        title=first.title,
                        entry_id=eid,
                        chapter=_chapter(first),
                        page=first.page_start,
                        season=first.applies_from,
                        words=[Words(text=_passage(_words(article)), change="removed")],
                    )
                )
    return out


def unknown_words(old: Sequence[Chunk], new: Sequence[Chunk], known: str = "") -> list[str]:
    """Words of the new issue that neither the old one nor `known` has. Most are new in the rules;
    a wrongly read letter shows here too."""
    words = re.compile(r"[^\W\d_]{4,}")
    seen = {w.lower() for c in old for w in words.findall(c.text)}
    seen |= {w.lower() for w in words.findall(known)}
    return sorted({w.lower() for c in new for w in words.findall(c.text)} - seen)
