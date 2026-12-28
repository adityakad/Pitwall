"""Browse the regulations: documents, contents, entries (articles) and their neighbours.

An *entry* is what a reader opens: one article clause, definition or appendix, with its parts
(long articles are split into several chunks) joined back together. Its id is the chunk id
without the part suffix, e.g. `sporting:B1.6.2`, `sporting:B5.2.2@2027` or
`technical:Appendix C1:plank`.
"""

import json
import re
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from pitwall.annotations import Definitions, Term, reference_ids
from pitwall.excerpts import Words, excerpts
from pitwall.ingest.changes import current_season, family_of, mark_edits, season
from pitwall.ingest.chunker import join_parts, without_table_marks
from pitwall.ingest.editions import Edition, load_editions
from pitwall.ingest.models import Chunk, Edit

_YEAR_IN_ID = re.compile(r"@\d{4}")
_FUTURE_CHAPTER = re.compile(r"\bChanges for \d{4}\b")
ARTICLE_QUERY = re.compile(r"^(?:art(?:icle)?\.?\s*)?([a-f]\d+(?:\.\d+)*)\.?$", re.IGNORECASE)


class EntrySummary(BaseModel):
    id: str
    document: str
    article_id: str
    title: str | None
    page: int
    applies_from: int | None = Field(
        default=None,
        description="Set for a text of another season than this one: the first it applies to.",
    )
    applies_until: int | None = Field(
        default=None, description="Last season this text applies to, if an approved change ends it."
    )
    lead: str = Field(
        default="", description="The text's opening words, for clauses without their own heading."
    )


class Season(BaseModel):
    """The text of an article in force from one season on."""

    year: int
    until: int | None = Field(default=None, description="Last season, if it is replaced again.")
    kind: Literal["current", "amended", "new", "restored", "moved", "removed"] = Field(
        description="'current': the first text there is, the only one if nothing changes. "
        "'restored': an earlier text applies again. 'moved': the same text under "
        "another number. 'removed': no such rule from this season on."
    )
    entry_id: str = Field(description="Entry holding the text (the last one, if it is removed).")
    article_id: str = Field(default="", description="The number the rule has then.")
    merged_into: str | None = Field(
        default=None, description="Entry that takes over most of a removed article's text."
    )
    edits: list[Edit] = Field(
        default_factory=list, description="What is different from the season before."
    )


class Printed(BaseModel):
    """Where another season's rulebook prints the same words."""

    season: int
    title: str
    issue: str
    page: int
    pdf_url: str | None = None


class Entry(EntrySummary):
    document_title: str
    issue: str
    heading_path: list[str]
    page_end: int
    text: str = Field(description="Verbatim regulation text, parts joined.")
    pdf_url: str | None = Field(default=None, description="Official PDF, opened at the page.")
    versions: list[EntrySummary] = Field(
        default_factory=list,
        description="The same article in force at other times (current rule, approved changes).",
    )
    seasons: list[Season] = Field(
        default_factory=list,
        description="The article through the seasons, with every edit; one if nothing changes.",
    )
    same_as: str | None = Field(
        default=None, description="Id of the version this one repeats word for word, if any."
    )
    repeated: Printed | None = Field(
        default=None,
        description="Another season's rulebook that has this rule word for word, if any.",
    )
    terms: list[Term] = Field(
        default_factory=list, description="Defined terms the text uses, with their definitions."
    )
    references: dict[str, str] = Field(
        default_factory=dict,
        description="Articles the text refers to -> the entry each one opens.",
    )
    previous: EntrySummary | None = None
    next: EntrySummary | None = None


class ChangedEntry(BaseModel):
    """One approved change: an article, from the season it reads differently."""

    entry: EntrySummary
    family: str = Field(description="The rule through all its versions, by its id now.")
    before: str | None = Field(default=None, description="The number it had, if that changes.")
    chapter: str
    season: Season = Field(description="Without the edits: `excerpts` shows the first of them.")
    excerpts: list[list[Words]] = Field(
        description="What changes, with the words around it. For a new rule its opening words."
    )
    more: int = Field(default=0, description="Edits that the excerpts leave out.")


class Section(BaseModel):
    heading: str | None
    entries: list[EntrySummary]


class Chapter(BaseModel):
    heading: str
    sections: list[Section]


class Rulebook(BaseModel):
    """One season's rulebook, as published."""

    season: int
    title: str
    issue: str
    entries: int
    pdf_url: str | None = None


class Document(Rulebook):
    key: str
    earlier: list[Rulebook] = Field(
        default_factory=list, description="Rulebooks of the seasons before this one."
    )
    later: list[Rulebook] = Field(
        default_factory=list, description="Rulebooks published for the seasons after this one."
    )


class Contents(BaseModel):
    document: Document
    season: int
    chapters: list[Chapter]


LEAD_CHARS = 90
OPENING = 240  # characters of a new rule in the list of changes


def rule_start(chunk: Chunk, text: str) -> int:
    """Where the rule begins, after the article id ("B5.1.2 ...") and a heading that repeats the
    title."""
    at = 0
    if text.upper().startswith(chunk.article_id.upper()):
        at = len(chunk.article_id)
        at = len(text) - len(text[at:].lstrip(" .:\n"))
    if chunk.title and text[at:].startswith(chunk.title):
        at += len(chunk.title)
        at = len(text) - len(text[at:].lstrip(" .:\n"))
    return at


def lead(chunk: Chunk, chars: int = LEAD_CHARS) -> str:
    """Opening words of the rule."""
    text = " ".join(without_table_marks(chunk.text).split())
    text = text[rule_start(chunk, text) :]
    if len(text) <= chars:
        return text
    return text[:chars].rsplit(" ", 1)[0] + " …"


def entry_id(chunk: Chunk) -> str:
    return chunk.chunk_id.split("#", 1)[0]


def without_year(eid: str) -> str:
    """'sporting:B2.5.2@2027' -> 'sporting:B2.5.2': the place in the rulebook, whatever rule is
    there. For the versions of one rule, see `family_of`."""
    return _YEAR_IN_ID.sub("", eid)


class Library:
    def __init__(
        self,
        chunks: list[Chunk],
        pdf_urls: dict[tuple[str, int], str] | None = None,
        editions: Sequence[Edition] = (),
    ) -> None:
        self._pdf_urls = pdf_urls or {}
        groups: dict[str, list[Chunk]] = {}
        for chunk in chunks:  # file order is reading order within each document
            groups.setdefault(entry_id(chunk), []).append(chunk)
        self._entries = {eid: sorted(parts, key=lambda c: c.part) for eid, parts in groups.items()}
        self._editions = {(e.document, e.season): e for e in editions}
        self._pages = {
            (e.season, p.entry_id): p.page for e in editions for p in e.entries
        }  # where a later rulebook prints an entry
        self._seasons: dict[str, list[Season]] = {}
        self._changes: list[ChangedEntry] | None = None
        self.now = current_season(chunks)  # the season whose rules are in force
        books = [self.now, *(e.season for e in editions)]
        self.first, self.latest = min(books), max(books)  # seasons that have a rulebook here
        # document -> season -> entries in reading order
        self._order: dict[str, dict[int, list[str]]] = {}
        for eid, parts in self._entries.items():
            order = self._order.setdefault(parts[0].document, {self.now: []})
            order.setdefault(parts[0].applies_from or self.now, []).append(eid)
        for edition in editions:
            if edition.document in self._order:
                self._order[edition.document][edition.season] = [
                    p.entry_id for p in edition.entries
                ]

    @classmethod
    def load(
        cls,
        chunks_path: Path,
        sources_path: Path | None = None,
        chunks: list[Chunk] | None = None,
    ) -> "Library":
        """`chunks`: those of `chunks_path`, if they are loaded already."""
        from pitwall.retrieval.base import load_chunks

        urls = {}
        if sources_path and sources_path.exists():
            docs = json.loads(sources_path.read_text())["documents"]
            urls = {(d["key"], d["season"]): d["url"] for d in docs}
        editions = load_editions(chunks_path.with_name("editions.json"))
        return cls(load_chunks(chunks_path) if chunks is None else chunks, urls, editions)

    def __len__(self) -> int:
        return len(self._entries)

    def _summary(self, eid: str) -> EntrySummary:
        first = self._entries[eid][0]
        return EntrySummary(
            id=eid,
            document=first.document,
            article_id=first.article_id,
            title=first.title,
            page=first.page_start,
            applies_from=first.applies_from,
            applies_until=first.applies_until,
            lead=lead(first),
        )

    @cached_property
    def _versions(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for eid, parts in self._entries.items():
            out.setdefault(family_of(parts[0]), []).append(eid)
        return out

    def family(self, eid: str) -> str:
        """The rule through all its versions, by its id now."""
        return family_of(self._entries[eid][0])

    def documents(self) -> list[Document]:
        out = []
        for key, seasons in self._order.items():
            now = seasons[self.now] or next(filter(None, seasons.values()))
            first = self._entries[now[0]][0]
            year = int(first.document_title[:4])
            others = [
                Rulebook(
                    season=e.season,
                    title=e.title,
                    issue=e.issue,
                    entries=len(e.entries),
                    pdf_url=self._pdf_urls.get((key, e.season)),
                )
                for e in self._editions.values()
                if e.document == key
            ]
            out.append(
                Document(
                    key=key,
                    season=year,
                    title=first.document_title,
                    issue=first.issue,
                    entries=len(now),
                    pdf_url=self._pdf_urls.get((key, year)),
                    earlier=[book for book in others if book.season < year],
                    later=[book for book in others if book.season > year],
                )
            )
        return out

    def contents(self, document: str, season: int | None = None) -> Contents | None:
        """What a rulebook holds: the one in force, or another season's."""
        doc = next((d for d in self.documents() if d.key == document), None)
        if doc is None:
            return None
        season = season or doc.season
        if season != doc.season and (document, season) not in self._editions:
            return None
        chapters: dict[str, tuple[str, dict[str | None, list[EntrySummary]]]] = {}
        for eid in self._order[document][self.now if season == doc.season else season]:
            first = self._entries[eid][0]
            path = first.heading_path
            heading = path[0] if path else f"{first.article_id.upper()}: {first.title or ''}"
            section = path[1] if len(path) > 1 else None
            _, sections = chapters.setdefault(chapter_id(eid), (heading.strip(" :"), {}))
            sections.setdefault(section, []).append(self._summary(eid))
        return Contents(
            document=doc,
            season=season,
            chapters=[
                Chapter(
                    heading=heading,
                    sections=[Section(heading=s, entries=e) for s, e in sections.items()],
                )
                for heading, sections in chapters.values()
            ],
        )

    def entry(self, eid: str) -> Entry | None:
        parts = self._entries.get(eid)
        if parts is None:
            return None
        first, last = parts[0], parts[-1]
        order = self._order[first.document][first.applies_from or self.now]
        i = order.index(eid)
        siblings = self._versions[family_of(first)]
        text = self.text(eid)
        year = first.applies_from or self.now
        url = self._pdf_urls.get((first.document, int(first.document_title[:4])))
        return Entry(
            **self._summary(eid).model_dump(),
            document_title=first.document_title,
            issue=first.issue,
            heading_path=first.heading_path,
            page_end=last.page_end,
            text=text,
            pdf_url=f"{url}#page={first.page_start}" if url else None,
            versions=[self._summary(s) for s in siblings if s != eid],
            seasons=self.seasons(eid),
            same_as=first.same_as,
            repeated=self._repeated(eid),
            terms=self._definitions.used_in(text, first.document, year, exclude=eid),
            references={
                article: target
                for article in reference_ids(text)
                if article != first.article_id and (target := self._article(article, year))
            },
            previous=self._summary(order[i - 1]) if i > 0 else None,
            next=self._summary(order[i + 1]) if i + 1 < len(order) else None,
        )

    def _repeated(self, eid: str) -> Printed | None:
        first = self._entries[eid][0]
        page = self._pages.get((first.same_in, eid))
        if page is None:
            return None
        edition = self._editions[first.document, first.same_in]
        url = self._pdf_urls.get((first.document, edition.season))
        return Printed(
            season=edition.season,
            title=edition.title,
            issue=edition.issue,
            page=page,
            pdf_url=f"{url}#page={page}" if url else None,
        )

    def parts(self, eid: str) -> list[Chunk]:
        return self._entries.get(eid, [])

    def article_id(self, eid: str) -> str:
        return self._entries[eid][0].article_id

    def text(self, eid: str) -> str:
        return join_parts([p.text for p in self._entries[eid]])

    def seasons(self, eid: str) -> list[Season]:
        """The article's texts in the order they apply. Compared once, then remembered."""
        if (name := self.family(eid)) not in self._seasons:
            self._seasons[name] = self._compare_seasons(eid)
        return self._seasons[name]

    def _compare_seasons(self, eid: str) -> list[Season]:
        versions = self._versions[self.family(eid)]
        first = self._entries[eid][0]
        changed = first.changes[0].year if first.changes else self.now + 1
        out = []
        for vid in versions:
            chunk = self._entries[vid][0]
            in_force_before = chunk.past or chunk.applies_from is None
            if in_force_before and season(chunk) < changed:
                until = first.changes[0].year - 1 if first.changes else None
                out.append(
                    Season(
                        year=season(chunk),
                        until=until,
                        kind="current",
                        entry_id=vid,
                        article_id=chunk.article_id,
                    )
                )
        for change in first.changes:
            edits = []
            after = self._entries[change.entry_id][0]
            if out and change.kind in ("amended", "restored"):
                before = out[-1].entry_id
                edits = mark_edits(
                    self._entries[before][0], self.text(before), after, self.text(change.entry_id)
                )
            out.append(
                Season(
                    **change.model_dump(exclude={"summary"}),
                    article_id=after.article_id,
                    edits=edits,
                )
            )
        return out

    def changes(self) -> list[ChangedEntry]:
        """Every approved change, by season, then in reading order."""
        if self._changes is None:
            self._changes = self._list_changes()
        return self._changes

    def _list_changes(self) -> list[ChangedEntry]:
        found = []
        seen = set()
        for eid, parts in self._entries.items():
            if (name := self.family(eid)) in seen or not parts[0].changes:
                continue
            seen.add(name)
            number = None
            for version in self.seasons(eid):
                if version.kind != "current":
                    shown, more = self._excerpts(version)
                    found.append(
                        ChangedEntry(
                            entry=self._summary(version.entry_id),
                            family=name,
                            before=number if number != version.article_id else None,
                            chapter=self._chapter(version.entry_id),
                            season=version.model_copy(update={"edits": []}),
                            excerpts=shown,
                            more=more,
                        )
                    )
                number = version.article_id
        return sorted(
            found,
            key=lambda c: (c.season.year, c.entry.document, _reading_order(c.entry.article_id)),
        )

    def _excerpts(self, version: Season) -> tuple[list[list[Words]], int]:
        if version.kind == "moved":  # nothing else is different
            return [], 0
        first, text = self._entries[version.entry_id][0], self.text(version.entry_id)
        if version.kind in ("new", "removed"):
            change = "removed" if version.kind == "removed" else None
            return [[Words(text=lead(first, OPENING), change=change)]], 0
        return excerpts(text, version.edits, rule_start(first, text))

    @cached_property
    def _definitions(self) -> Definitions:
        return Definitions(
            {eid: (parts[0], self.text(eid)) for eid, parts in self._entries.items()}
        )

    def _chapter(self, eid: str) -> str:
        """The chapter an entry is printed in. A rule announced for a later season is printed
        under "Changes for 2027", so its chapter comes from the current rules around it."""
        path = self._entries[eid][0].heading_path
        if path and not _FUTURE_CHAPTER.search(" ".join(path)):
            return path[0]
        if chapter := self._chapters.get(chapter_id(eid)):
            return chapter
        first = self._entries[eid][0]  # an appendix printed as one text
        return ": ".join(part for part in (first.article_id, first.title) if part)

    @cached_property
    def _chapters(self) -> dict[str, str]:
        """ "sporting:B5" -> "ARTICLE B5: ..."."""
        return {
            chapter_id(eid): parts[0].heading_path[0]
            for eid, parts in self._entries.items()
            if parts[0].applies_from is None and parts[0].heading_path
        }

    @cached_property
    def _numbers(self) -> dict[int, dict[str, str]]:
        """Season -> article id -> its entry, for each rulebook, as a number can move to another
        rule. A heading without a text of its own (C3.10) stands for the first clause under it."""
        books: dict[int, dict[str, str]] = {}
        for seasons in self._order.values():
            for year, order in seasons.items():
                numbers = books.setdefault(year, {})
                for eid in order:
                    if not _is_definition(eid):
                        numbers.setdefault(self._entries[eid][0].article_id, eid)
        for numbers in books.values():
            for article, eid in list(numbers.items()):
                while "." in article:
                    article = article.rsplit(".", 1)[0]
                    numbers.setdefault(article, eid)
        return books

    def _article(self, article: str, year: int) -> str | None:
        """The entry for an article as it reads in `year`."""
        eid = self._numbers.get(self._published(year), {}).get(article)
        if eid is None:
            return None
        return self.in_force(eid, year)

    def rules(self, number: str, year: int) -> list[str]:
        """The rule with this number in `year`'s rulebook, as it reads that year. For a heading
        ("B5", "C3.10"), every rule under it, in reading order. A number can be another rule's in
        another season, and a rule can have gone by then: its last entry says so."""
        wanted = number.upper()
        entries = [(self._entries[eid][0].article_id.upper(), eid) for eid in self.rulebook(year)]
        whole = [eid for name, eid in entries if name == wanted and not _is_definition(eid)]
        found = whole or [e for name, e in entries if name.startswith(f"{wanted}.")]
        return [self.in_force(eid, year) for eid in found]

    def rulebook(self, year: int) -> list[str]:
        """Every entry of the newest rulebooks published for `year` or before it."""
        published = self._published(year)
        return [e for seasons in self._order.values() for e in seasons.get(published, ())]

    def _published(self, year: int) -> int:
        """The season of the newest rulebooks for `year` or before it, else the earliest."""
        books = {self.now, *(season for _, season in self._editions)}
        return max((season for season in books if season <= year), default=min(books))

    def in_force(self, eid: str, year: int) -> str:
        """The entry with a rule's text in `year`."""
        until = [s for s in self.seasons(eid) if s.year <= year]
        return until[-1].entry_id if until else eid

    def find_article(self, query: str) -> list[EntrySummary]:
        """Article id lookup ("B1.7.1", "Art. c3.10"), current rules first, in reading order.
        A heading id with no text of its own (C3.10) gives the clauses under it."""
        match = ARTICLE_QUERY.match(query.strip())
        if not match:
            return []
        wanted = match.group(1).upper()
        articles = [
            (eid, parts[0].article_id.upper())
            for eid, parts in self._entries.items()
            if not _is_definition(eid)
        ]
        found = [eid for eid, art in articles if art == wanted] or [
            eid for eid, art in articles if art.startswith(wanted + ".")
        ]
        return sorted((self._summary(e) for e in found), key=lambda e: e.applies_from or 0)


def _reading_order(article_id: str) -> tuple[bool, list[int]]:
    """Sort key: B5.2 before B5.14, and articles before appendices."""
    return article_id.startswith("Appendix"), [int(n) for n in re.findall(r"\d+", article_id)]


def chapter_id(eid: str) -> str:
    """'sporting:B5.2.2' -> 'sporting:B5'; a definition's is its appendix."""
    document, article = without_year(eid).split(":")[:2]
    return f"{document}:{article.split('.')[0]}"


def _is_definition(eid: str) -> bool:
    """Definitions share their appendix's article id ("sporting:Appendix B1:current-car")."""
    return ":" in eid.split(":", 1)[1]
