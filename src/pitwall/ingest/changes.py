"""What each approved future version of an article changes, worked out from the text.

The FIA prints the rules for 2027 and 2028 as whole articles, without saying what is different.
Some are word for word the current rule, and some go back to it a year later. Comparing them
here means the answer model is told the exact change, and never has to spot it (or invent one).
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from difflib import SequenceMatcher
from itertools import accumulate

from pitwall.ingest.chunker import join_parts
from pitwall.ingest.models import Change, Chunk, Edit

EARLIEST = 2026  # the first season whose rules are here
CONTEXT = (5, 3)  # words of unchanged text shown before and after an edit
MAX_EDITS = 6
MAX_WORDS = 30  # longest passage quoted in a summary
MAX_GAP = 8  # most unchanged words that marks may run over
REWRITTEN = 0.5  # below this similarity a list of edits no longer helps

_YEAR_IN_ID = re.compile(r"@\d{4}")
_PUNCTUATION = ".,;:!?\"'“”()"
# Typed one way in one version and another way in the next, which changes nothing.
_SAME = str.maketrans(
    {
        "\N{LEFT SINGLE QUOTATION MARK}": "'",
        "\N{RIGHT SINGLE QUOTATION MARK}": "'",
        "\N{NON-BREAKING HYPHEN}": "-",
        "\N{MINUS SIGN}": "-",
        "\N{EN DASH}": "-",
    }
)


def entry_of(chunk: Chunk) -> str:
    return chunk.chunk_id.split("#", 1)[0]


def family_of(chunk: Chunk) -> str:
    """The same id for every version of an article: 'sporting:B2.5.2@2027' -> 'sporting:B2.5.2'."""
    return chunk.family or _YEAR_IN_ID.sub("", entry_of(chunk))


def season(chunk: Chunk) -> int:
    """First season the text applies to. The rules in force are those of their rulebook's year, and
    older if the rulebook before it had the same words."""
    first = chunk.applies_from or int(chunk.document_title[:4])
    return min(first, chunk.same_in or first)


def current_season(chunks: Iterable[Chunk]) -> int:
    """The season whose rules are in force, 0 if there are none. Every text tells it: one in force
    by its rulebook, one that is over or still to come by when it was or will be the rule."""

    def now(chunk: Chunk) -> int:
        if chunk.past:
            return (chunk.applies_until or 0) + 1
        return season(chunk) - 1 if chunk.applies_from else int(chunk.document_title[:4])

    return min(map(now, chunks), default=0)


def comparable(chunk: Chunk, text: str) -> list[str]:
    """The rule itself, without the article number and heading it may start with."""
    text = " ".join(text.translate(_SAME).split())
    for lead in (chunk.article_id, chunk.title):
        if lead and text.lower().startswith(lead.lower()):
            text = text[len(lead) :].lstrip(" .:")
    return text.split()


def _key(word: str) -> str:
    return word.strip(_PUNCTUATION).lower()


def _letters(words: list[str]) -> str:
    return "".join(c for word in words for c in word.lower() if c not in _PUNCTUATION)


def edits(old: list[str], new: list[str]) -> list[tuple[int, int, int, int]]:
    """Changed word ranges (old start, old end, new start, new end); neighbours are merged."""
    if _letters(old) == _letters(new):  # only the spaces are different
        return []
    matcher = SequenceMatcher(None, [_key(w) for w in old], [_key(w) for w in new], autojunk=False)
    out: list[tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if out and i1 - out[-1][1] <= 2:
            out[-1] = (out[-1][0], i2, out[-1][2], j2)
        else:
            out.append((i1, i2, j1, j2))
    # "RV-PU- ERS" for "RV-PU-ERS", or a comma more
    return [e for e in out if _letters(old[e[0] : e[1]]) != _letters(new[e[2] : e[3]])]


def _readable(found: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    """Join edits when fewer words stay the same between them than change on either side. In a
    rewritten passage those few words match by chance, and only cut it to pieces."""
    out = found[:1]
    for i1, i2, j1, j2 in found[1:]:
        p1, p2, q1, q2 = out[-1]
        if i1 - p2 <= min(MAX_GAP, max(p2 - p1, q2 - q1), max(i2 - i1, j2 - j1)):
            out[-1] = (p1, i2, q1, j2)
        else:
            out.append((i1, i2, j1, j2))
    return out


def mark_edits(before: Chunk, old_text: str, after: Chunk, new_text: str) -> list[Edit]:
    """The edits that turn the old version's whole text into the new one's, placed in the new."""
    old, new = list(re.finditer(r"\S+", old_text)), new_text.split()
    old_rule, new_rule = comparable(before, old_text), comparable(after, new_text)
    old, new_lead = old[len(old) - len(old_rule) :], len(new) - len(new_rule)
    ends = [0, *accumulate(len(word) for word in new)]
    out = []
    for i1, i2, j1, j2 in _readable(edits(old_rule, new_rule)):
        removed = old_text[old[i1].start() : old[i2 - 1].end()] if i2 > i1 else ""
        added = "".join(new[new_lead + j1 : new_lead + j2])
        length = len(added)
        # "305km," becomes "290km,": the comma stays
        while removed and length and removed[-1] == added[length - 1] in ".,;:":
            removed, length = removed[:-1], length - 1
        out.append(Edit(at=ends[new_lead + j1], added=length, removed=removed))
    return out


def _quote(words: list[str]) -> str:
    if len(words) > MAX_WORDS:
        words = [*words[:MAX_WORDS], "…"]
    return f"“{' '.join(words)}”"


def describe(old: list[str], new: list[str]) -> str:
    """One line for the edits between two versions, each with a few words around it."""
    found = edits(old, new)
    if not found:
        return ""
    before, after = CONTEXT
    if SequenceMatcher(None, old, new, autojunk=False).ratio() < REWRITTEN:
        return "rewritten"
    lines = []
    for i1, i2, j1, j2 in found[:MAX_EDITS]:
        was, now = old[i1:i2], new[j1:j2]
        if was and now:
            was = old[max(0, i1 - before) : i2 + after]
            now = new[max(0, j1 - before) : j2 + after]
            lines.append(f"{_quote(was)} becomes {_quote(now)}")
        elif was:
            lines.append(f"{_quote(was)} is removed")
        else:
            lines.append(f"{_quote(now)} is added")
    if len(found) > MAX_EDITS:
        lines.append(f"and {len(found) - MAX_EDITS} more edits")
    return "; ".join(lines)


def mark_changes(chunks: list[Chunk]) -> list[Chunk]:
    """Fill in `applies_until`, `same_as` and `changes` on every article that has an approved
    future version."""
    families: dict[str, dict[str, list[Chunk]]] = defaultdict(lambda: defaultdict(list))
    for chunk in chunks:
        families[family_of(chunk)][entry_of(chunk)].append(chunk)

    for family in families.values():
        versions = sorted(family.values(), key=lambda parts: season(parts[0]))
        if all(parts[0].applies_from is None for parts in versions):
            continue
        texts = [
            comparable(parts[0], join_parts([c.text for c in sorted(parts, key=lambda c: c.part)]))
            for parts in versions
        ]
        changes: list[Change] = []
        live = 0  # the version in force before the one being looked at
        for i, parts in enumerate(versions):
            year = season(parts[0])
            if parts[0].applies_from is None:
                continue
            if i == 0:  # no current version to compare with
                changes.append(Change(year=year, kind="new", entry_id=entry_of(parts[0])))
                continue
            twin = next((j for j in range(i) if not edits(texts[j], texts[i])), None)
            if twin is not None:
                for chunk in parts:
                    chunk.same_as = entry_of(versions[twin][0])
            unchanged = twin is not None and not edits(texts[live], texts[i])
            if unchanged and parts[0].article_id == versions[live][0].article_id:
                continue  # says exactly what already applied
            kind = "amended" if twin is None else "moved" if unchanged else "restored"
            for chunk in versions[live]:
                chunk.applies_until = year - 1
            if changes:
                changes[-1].until = year - 1
            changes.append(
                Change(
                    year=year,
                    kind=kind,
                    entry_id=entry_of(versions[twin if kind == "restored" else i][0]),
                    summary=describe(texts[live], texts[i]),
                )
            )
            live = i
        for parts in versions:
            for chunk in parts:
                chunk.changes = [c.model_copy() for c in changes]
    return chunks
