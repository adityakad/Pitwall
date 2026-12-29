"""Fits the rulebook of a later season into the one in force.

The FIA publishes next season's rulebook while this season's still applies. Most of it is the same
rules again, so only the articles that differ are kept as versions of their own ("@2027"); the
others are marked as repeated, and stay one entry. The numbers can't be trusted for this: when an
article goes, those after it move up, so Art. B8.2.7 is one rule in 2026 and another in 2027.
Articles are matched by what they say first, and by their number and heading only after that.
"""

import json
import re
from collections import Counter
from collections.abc import Sequence
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import BaseModel, Field

from pitwall.ingest.changes import comparable, edits, entry_of, family_of, mark_changes
from pitwall.ingest.chunker import join_parts
from pitwall.ingest.models import Change, Chunk

ALIKE = 0.5  # of the words in the same order: enough to be the same article, edited
SAME_NUMBER, SAME_HEADING = 0.15, 0.05  # what those add, to choose between similar articles
SAME_TERM = 0.9  # "FPP Relevant Person" and "FP Relevant Person": one definition, renamed
INSIDE = 0.5  # of an article's phrases found in another one: that one took it over
PHRASE = 4  # words
A_RULE = 5  # words: less is a caption, or a heading's leftovers

_REFERENCE = re.compile(r"\b[A-F]\d+(?:\.\d+)+")


class Printed(BaseModel):
    """Where a rulebook prints an entry."""

    entry_id: str
    page: int


class Edition(BaseModel):
    """The rulebook of another season than the current one, the next or the one before: its entries
    in reading order. Those that say the same as now are the current ones."""

    document: str
    season: int
    title: str
    issue: str
    entries: list[Printed] = Field(default_factory=list)


class _Article:
    def __init__(self, parts: list[Chunk]) -> None:
        self.parts = parts
        self.first = parts[0]
        self.id = entry_of(parts[0])
        self.text = join_parts([p.text for p in sorted(parts, key=lambda c: c.part)])
        self.words = comparable(self.first, self.text)
        # "Article B8.2.9" that became "Article B8.2.7" is no difference when matching
        self.plain = [_REFERENCE.sub("§", w).lower() for w in self.words]
        self.count = Counter(self.plain)
        self.heading = (self.first.title or "").lower()
        opening = self.text.split("\n", 1)[0].lower()
        self.own_heading = bool(self.heading) and self.heading in opening
        self.is_definition = self.id.count(":") > 1  # 'sporting:Appendix B1:current-car'


def articles_of(chunks: Sequence[Chunk]) -> dict[str, _Article]:
    groups: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        groups.setdefault(entry_of(chunk), []).append(chunk)
    return {eid: _Article(parts) for eid, parts in groups.items()}


def _likeness(a: _Article, b: _Article) -> float:
    shared, total = (a.count & b.count).total(), len(a.plain) + len(b.plain)
    if not total or 2 * shared / total < ALIKE:  # can't be more alike than this
        return 0.0
    return SequenceMatcher(None, a.plain, b.plain, autojunk=False).ratio()


def match(old: dict[str, _Article], new: dict[str, _Article]) -> dict[str, str]:
    """Id in the later rulebook -> id of the same article now."""
    pairs = {eid: eid for eid in new if eid in old and not edits(old[eid].words, new[eid].words)}
    left_old = [a for eid, a in old.items() if eid not in pairs]
    left_new = [a for eid, a in new.items() if eid not in pairs]

    def alike(a: _Article, b: _Article) -> float:
        # "... has the meaning given to that term in the ISC": the same words for any term
        term = SequenceMatcher(None, a.heading, b.heading).ratio()
        if (a.is_definition or b.is_definition) and term < SAME_TERM:
            return 0.0
        score = _likeness(a, b)
        if score < ALIKE:
            return 0.0
        return score + SAME_NUMBER * (a.id == b.id) + SAME_HEADING * (a.heading == b.heading)

    def pair_up(score) -> None:
        """Best pairs first; an article is only used once."""
        found = [(s, a.id, b.id) for a in left_old for b in left_new if (s := score(a, b))]
        for _, a, b in sorted(found, key=lambda f: -f[0]):
            if b not in pairs and a not in pairs.values():
                pairs[b] = a
        left_old[:] = [a for a in left_old if a.id not in pairs.values()]
        left_new[:] = [b for b in left_new if b.id not in pairs]

    pair_up(alike)
    # What is left was rewritten. A heading of its own says what an article is about.
    pair_up(lambda a, b: a.own_heading and b.own_heading and a.heading == b.heading)
    pair_up(lambda a, b: a.id == b.id)
    return pairs


def _phrases(article: _Article) -> set[tuple[str, ...]]:
    words = article.plain
    return {tuple(words[i : i + PHRASE]) for i in range(len(words) - PHRASE + 1)}


def _taken_over_by(gone: _Article, articles: Sequence[_Article]) -> _Article | None:
    """The article that now holds most of what a removed one said."""
    said = _phrases(gone)
    if not said:
        return None
    found = max(articles, key=lambda a: len(said & _phrases(a)))
    return found if len(said & _phrases(found)) >= INSIDE * len(said) else None


def _of_season(chunk: Chunk, year: int) -> Chunk:
    """'sporting:B8.2.7#1' -> 'sporting:B8.2.7@2027#1', in force from then on."""
    name = f"{chunk.document}:{chunk.article_id}"
    return chunk.model_copy(
        update={
            "chunk_id": f"{name}@{year}{chunk.chunk_id.removeprefix(name)}",
            "applies_from": year,
        }
    )


def add_edition(current: list[Chunk], later: list[Chunk]) -> tuple[list[Chunk], Edition]:
    """The rules of both seasons as one list. What the current rulebook announces for that
    season is left out, as the later one has it all, in its final form."""
    year = int(later[0].document_title[:4])
    current = [c for c in current if (c.applies_from or 0) < year]
    now = articles_of([c for c in current if c.applies_from is None])
    then = articles_of([c for c in later if c.applies_from is None])
    beyond = [c for c in later if c.applies_from]  # that rulebook's own approved changes
    pairs = match(now, then)

    edition = Edition(
        document=later[0].document,
        season=year,
        title=later[0].document_title,
        issue=later[0].issue,
    )
    versions: list[Chunk] = []
    where: dict[str, str] = {}  # id in the later rulebook -> its entry here
    for eid, article in then.items():
        before = pairs.get(eid)
        if before == eid and not edits(now[eid].words, article.words):
            for chunk in now[eid].parts:
                chunk.same_in = year
            where[eid] = eid
        else:
            parts = [_of_season(c, year) for c in article.parts]
            where[eid] = entry_of(parts[0])
            for part in parts:
                part.family = before or where[eid]
            versions += parts
        edition.entries.append(Printed(entry_id=where[eid], page=article.first.page_start))

    for chunk in beyond:  # numbered as in the later rulebook
        eid = re.sub(r"@\d{4}", "", entry_of(chunk))
        chunk.family = pairs.get(eid) or where.get(eid) or entry_of(chunk)

    chunks = mark_changes([*current, *versions, *beyond])
    for eid, article in now.items():
        if eid in pairs.values() or len(article.words) < A_RULE:
            continue
        heir = _taken_over_by(article, list(then.values()))
        change = Change(
            year=year,
            kind="removed",
            entry_id=eid,
            merged_into=where[heir.id] if heir else None,
        )
        for chunk in article.parts:
            chunk.applies_until = year - 1
            chunk.changes = [change.model_copy()]
    return chunks, edition


def as_of_the_later(
    chunks: list[Chunk], edition: Edition, later: Sequence[Chunk]
) -> tuple[list[Chunk], Edition]:
    """The same rules once the later season has begun: its rulebook is the one in force, and what
    it no longer has is a text of the season before. Every rule keeps its id, so links to it
    stay good. `later`: that rulebook, as it was given to `add_edition`. What comes back
    with the rules is the rulebook of the season before."""
    entries: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        entries.setdefault(entry_of(chunk), []).append(chunk)
    before = [parts for parts in entries.values() if parts[0].applies_from is None]
    past = int(before[0][0].document_title[:4])
    first = before[0][0]
    printed = Edition(
        document=first.document,
        season=past,
        title=first.document_title,
        issue=first.issue,
        entries=[Printed(entry_id=entry_of(p[0]), page=p[0].page_start) for p in before],
    )

    now: list[Chunk] = []
    articles: dict[str, list[Chunk]] = {}
    for chunk in later:
        if chunk.applies_from is None:
            articles.setdefault(entry_of(chunk), []).append(chunk)
    for place, parts in zip(edition.entries, articles.values(), strict=True):
        own = entries.pop(place.entry_id)
        if own[0].applies_from is None:  # word for word the same: as this rulebook prints it
            now += [
                part.model_copy(
                    update={
                        "same_in": past,
                        "applies_until": own[0].applies_until,
                        "changes": own[0].changes,
                    }
                )
                for part in parts
            ]
            continue
        for part in own:
            part.applies_from = None
            if twin := part.same_as:  # only its number is new: now the other one is the double
                part.same_as = None
                for chunk in entries[twin]:
                    chunk.same_as, chunk.family = place.entry_id, twin
        now += own

    rest = [chunk for parts in entries.values() for chunk in parts]
    for chunk in rest:
        if chunk.applies_from is None:
            chunk.applies_from = chunk.applies_until = past
            chunk.past = True
    return [*now, *rest], printed


def combine(
    rulebooks: Sequence[list[Chunk]], season: int | None = None
) -> tuple[list[Chunk], list[Edition]]:
    """One document's rulebooks, earliest season first, as one list. `season`: the one whose rules
    are in force, the first or the second of them. The first, if it isn't given."""
    current, *later = rulebooks
    chunks = current if later else mark_changes(current)
    editions = []
    for rulebook in later:
        chunks, edition = add_edition(chunks, rulebook)
        editions.append(edition)
    seasons = [int(book[0].document_title[:4]) for book in rulebooks]
    if season and season != seasons[0]:
        if season not in seasons[1:2] or len(seasons) > 2:
            raise ValueError(f"no rulebooks to show {season} as the current season: {seasons}")
        chunks, editions[0] = as_of_the_later(chunks, editions[0], later[0])
    _file_under_chapters(chunks)
    return chunks, editions


def _file_under_chapters(chunks: Sequence[Chunk]) -> None:
    """An announced text is printed as "Changes for 2028 > C5.5", without its chapter, "Power
    unit". The rule it changes says which that is, and search needs to know."""
    home = {entry_of(c): c.heading_path for c in chunks if not c.announced}
    home |= {family_of(c): c.heading_path for c in chunks if c.applies_from is None}
    for chunk in chunks:
        if chunk.announced and (path := home.get(family_of(chunk))):
            chunk.heading_path = [*chunk.heading_path[:2], *path]


def save_editions(path: Path, editions: Sequence[Edition]) -> None:
    path.write_text(json.dumps([e.model_dump() for e in editions], ensure_ascii=False))


def load_editions(path: Path) -> list[Edition]:
    if not path.exists():
        return []
    return [Edition.model_validate(e) for e in json.loads(path.read_text())]
