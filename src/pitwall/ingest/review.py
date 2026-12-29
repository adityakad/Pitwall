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

from pitwall.ingest.changes import REWRITTEN, edits, readable
from pitwall.ingest.editions import articles_of, match
from pitwall.ingest.models import Chunk

AROUND = 6  # words of unchanged text shown on both sides of an edit
LONGEST = 80  # words of one passage: more tells whoever reads it little

# What Markdown, or GitHub, would take for something else: "@name" tells a person of that name.
_SPECIAL = re.compile(r"([\\`*_~\[\]|])")
_ENTITIES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", "@": "&#64;", "#": "&#35;"}


class Difference(BaseModel):
    kind: Literal["amended", "new", "removed", "moved"]  # "moved": only its number is another
    article_id: str  # in the new issue; the old one's, if it is removed
    was: str | None = None  # its number in the old issue, if that was another
    title: str | None = None
    entry_id: str
    page: int
    season: int | None = None  # for a text announced for a later season: the first it applies to
    text: str = ""  # Markdown: what goes struck through, what comes in bold


def plain(text: str) -> str:
    """Shown by Markdown as it stands here."""
    text = "".join(_ENTITIES.get(c, c) for c in text)
    return _SPECIAL.sub(r"\\\1", text)


def _passage(words: Sequence[str]) -> str:
    cut = [*words[:LONGEST], "…"] if len(words) > LONGEST else words
    return plain(" ".join(cut))


def marked(old: Sequence[str], new: Sequence[str]) -> str:
    """The new text around each edit, with the edit marked."""
    old, new = list(old), list(new)
    found = readable(edits(old, new))
    if not found:
        return ""
    if SequenceMatcher(None, old, new, autojunk=False).ratio() < REWRITTEN:
        return f"~~{_passage(old)}~~ **{_passage(new)}**"
    out: list[str] = []
    shown = 0  # words of the new text that are shown already
    for number, (i1, i2, j1, j2) in enumerate(found):
        start = max(shown, j1 - AROUND)
        if start > shown:
            out.append("…")
        out.append(plain(" ".join(new[start:j1])))
        out.append(f"~~{_passage(old[i1:i2])}~~" if i2 > i1 else "")
        out.append(f"**{_passage(new[j1:j2])}**" if j2 > j1 else "")
        following = found[number + 1][2] if number + 1 < len(found) else len(new)
        shown = min(j2 + AROUND, following)
        out.append(plain(" ".join(new[j2:shown])))
    if shown < len(new):
        out.append("…")
    return " ".join(piece for piece in out if piece)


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
                "page": article.first.page_start,
                "season": article.first.applies_from,
            }
            if eid not in pairs:
                text = f"**{_passage(article.words)}**"
                out.append(Difference(kind="new", text=text, **about))
                continue
            earlier = before[pairs[eid]]
            number = earlier.first.article_id
            was = number if number != article.first.article_id else None
            if text := marked(earlier.words, article.words):
                out.append(Difference(kind="amended", was=was, text=text, **about))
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
                        page=first.page_start,
                        season=first.applies_from,
                        text=f"~~{_passage(article.words)}~~",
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
