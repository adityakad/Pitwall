"""Browse the regulations: documents, contents, entries (articles) and their neighbours.

An *entry* is what a reader opens: one article clause, definition or appendix, with its parts
(long articles are split into several chunks) joined back together. Its id is the chunk id
without the part suffix, e.g. `sporting:B1.6.2`, `sporting:B5.2.2@2027` or
`technical:Appendix C1:plank`.
"""

import json
import re
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from pitwall.annotations import Definitions, Term, reference_ids
from pitwall.ingest.changes import mark_edits, season
from pitwall.ingest.chunker import join_parts, without_table_marks
from pitwall.ingest.models import Chunk, Edit

_YEAR_IN_ID = re.compile(r"@\d{4}")
ARTICLE_QUERY = re.compile(r"^(?:art(?:icle)?\.?\s*)?([bc]\d+(?:\.\d+)*)\.?$", re.IGNORECASE)


class EntrySummary(BaseModel):
    id: str
    document: str
    article_id: str
    title: str | None
    page: int
    applies_from: int | None = None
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
    kind: Literal["current", "amended", "new", "restored"] = Field(
        description="'restored': an earlier text applies again."
    )
    entry_id: str = Field(description="Entry holding the text.")
    edits: list[Edit] = Field(
        default_factory=list, description="What is different from the season before."
    )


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
    chapter: str
    season: Season
    text: str = Field(description="The whole text from that season; the edits point into it.")


class Section(BaseModel):
    heading: str | None
    entries: list[EntrySummary]


class Chapter(BaseModel):
    heading: str
    sections: list[Section]


class Document(BaseModel):
    key: str
    title: str
    issue: str
    entries: int
    pdf_url: str | None = None


class Contents(BaseModel):
    document: Document
    chapters: list[Chapter]


LEAD_CHARS = 90


def lead(chunk: Chunk) -> str:
    """Opening words of the text, without the article id it starts with ("B5.1.2 ...")."""
    text = " ".join(without_table_marks(chunk.text).split())
    if text.upper().startswith(chunk.article_id.upper()):
        text = text[len(chunk.article_id) :].lstrip(" .:")
    if chunk.title and text.startswith(chunk.title):  # a heading line repeats the title
        text = text[len(chunk.title) :].lstrip(" .:")
    if len(text) <= LEAD_CHARS:
        return text
    return text[:LEAD_CHARS].rsplit(" ", 1)[0] + " …"


def entry_id(chunk: Chunk) -> str:
    return chunk.chunk_id.split("#", 1)[0]


def family(eid: str) -> str:
    """The same id for every version of an entry: 'sporting:B2.5.2@2027' -> 'sporting:B2.5.2'."""
    return _YEAR_IN_ID.sub("", eid)


class Library:
    def __init__(self, chunks: list[Chunk], pdf_urls: dict[str, str] | None = None) -> None:
        self._pdf_urls = pdf_urls or {}
        groups: dict[str, list[Chunk]] = {}
        for chunk in chunks:  # file order is reading order within each document
            groups.setdefault(entry_id(chunk), []).append(chunk)
        self._entries = {eid: sorted(parts, key=lambda c: c.part) for eid, parts in groups.items()}
        self._order: dict[str, list[str]] = {}
        self._seasons: dict[str, list[Season]] = {}
        for eid, parts in self._entries.items():
            self._order.setdefault(parts[0].document, []).append(eid)

    @classmethod
    def load(cls, chunks_path: Path, sources_path: Path | None = None) -> "Library":
        from pitwall.retrieval.base import load_chunks

        urls = {}
        if sources_path and sources_path.exists():
            docs = json.loads(sources_path.read_text())["documents"]
            urls = {d["key"]: d["url"] for d in docs}
        return cls(load_chunks(chunks_path), urls)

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
        for eid in self._entries:
            out.setdefault(family(eid), []).append(eid)
        return out

    def documents(self) -> list[Document]:
        out = []
        for key, ids in self._order.items():
            first = self._entries[ids[0]][0]
            out.append(
                Document(
                    key=key,
                    title=first.document_title,
                    issue=first.issue,
                    entries=len(ids),
                    pdf_url=self._pdf_urls.get(key),
                )
            )
        return out

    def contents(self, document: str) -> Contents | None:
        ids = self._order.get(document)
        if ids is None:
            return None
        chapters: dict[str, dict[str | None, list[EntrySummary]]] = {}
        for eid in ids:
            first = self._entries[eid][0]
            path = first.heading_path
            chapter = path[0] if path else f"{first.article_id.upper()}: {first.title or ''}"
            section = path[1] if len(path) > 1 else None
            chapters.setdefault(chapter.strip(" :"), {}).setdefault(section, []).append(
                self._summary(eid)
            )
        doc = next(d for d in self.documents() if d.key == document)
        return Contents(
            document=doc,
            chapters=[
                Chapter(
                    heading=heading,
                    sections=[Section(heading=s, entries=e) for s, e in sections.items()],
                )
                for heading, sections in chapters.items()
            ],
        )

    def entry(self, eid: str) -> Entry | None:
        parts = self._entries.get(eid)
        if parts is None:
            return None
        first, last = parts[0], parts[-1]
        order = self._order[first.document]
        i = order.index(eid)
        siblings = self._versions[family(eid)]
        text = self.text(eid)
        year = season(first)
        url = self._pdf_urls.get(first.document)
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
            terms=self._definitions.used_in(text, first.document, year, exclude=eid),
            references={
                article: target
                for article in reference_ids(text)
                if article != first.article_id and (target := self._article(article, year))
            },
            previous=self._summary(order[i - 1]) if i > 0 else None,
            next=self._summary(order[i + 1]) if i + 1 < len(order) else None,
        )

    def parts(self, eid: str) -> list[Chunk]:
        return self._entries.get(eid, [])

    def text(self, eid: str) -> str:
        return join_parts([p.text for p in self._entries[eid]])

    def seasons(self, eid: str) -> list[Season]:
        """The article's texts in the order they apply. Compared once, then remembered."""
        if (name := family(eid)) not in self._seasons:
            self._seasons[name] = self._compare_seasons(eid)
        return self._seasons[name]

    def _compare_seasons(self, eid: str) -> list[Season]:
        versions = self._versions[family(eid)]
        first = self._entries[eid][0]
        out = []
        for vid in versions:
            chunk = self._entries[vid][0]
            if chunk.applies_from is None:
                until = first.changes[0].year - 1 if first.changes else None
                out.append(Season(year=season(chunk), until=until, kind="current", entry_id=vid))
        for change in first.changes:
            edits = []
            if out:
                before, after = out[-1].entry_id, change.entry_id
                edits = mark_edits(
                    self._entries[before][0],
                    self.text(before),
                    self._entries[after][0],
                    self.text(after),
                )
            out.append(Season(**change.model_dump(exclude={"summary"}), edits=edits))
        return out

    def changes(self) -> list[ChangedEntry]:
        """Every approved change, by season, then in reading order."""
        found = []
        for order in self._order.values():
            seen = set()
            for eid in order:
                if (name := family(eid)) in seen or not self._entries[eid][0].changes:
                    continue
                seen.add(name)
                for version in self.seasons(eid):
                    if version.kind != "current":
                        found.append(
                            ChangedEntry(
                                entry=self._summary(version.entry_id),
                                chapter=self._chapters.get(_chapter_id(version.entry_id), ""),
                                season=version,
                                text=self.text(version.entry_id),
                            )
                        )
        return sorted(
            found,
            key=lambda c: (c.season.year, c.entry.document, _reading_order(c.entry.article_id)),
        )

    @cached_property
    def _definitions(self) -> Definitions:
        return Definitions(
            {eid: (parts[0], self.text(eid)) for eid, parts in self._entries.items()}
        )

    @cached_property
    def _articles(self) -> dict[str, str]:
        """Article id -> its current entry. A heading without a text of its own (C3.10) stands
        for the first clause under it."""
        out: dict[str, str] = {}
        for eid, parts in self._entries.items():
            if not _is_definition(eid) and parts[0].applies_from is None:
                out.setdefault(parts[0].article_id, eid)
        for article, eid in list(out.items()):
            while "." in article:
                article = article.rsplit(".", 1)[0]
                out.setdefault(article, eid)
        return out

    @cached_property
    def _chapters(self) -> dict[str, str]:
        """ "sporting:B5" -> "ARTICLE B5: ...". New rules are printed under "Changes for 2027",
        so their chapter comes from the current rules around them."""
        return {
            _chapter_id(eid): parts[0].heading_path[0]
            for eid, parts in self._entries.items()
            if parts[0].applies_from is None and parts[0].heading_path
        }

    def _article(self, article: str, year: int) -> str | None:
        """The entry for an article as it reads in `year`."""
        eid = self._articles.get(article)
        if eid is None:
            return None
        in_force = [s for s in self.seasons(eid) if s.year <= year]
        return in_force[-1].entry_id if in_force else eid

    def find_article(self, query: str) -> list[EntrySummary]:
        """Article id lookup ("B1.7.1", "Art. c3.10"), current rules first, in reading order.
        A heading id with no text of its own (C3.10) gives the clauses under it."""
        match = ARTICLE_QUERY.match(query.strip())
        if not match:
            return []
        wanted = match.group(1).upper()
        articles = [
            (eid, self._entries[eid][0].article_id.upper())
            for order in self._order.values()
            for eid in order
            if not _is_definition(eid)
        ]
        found = [eid for eid, art in articles if art == wanted] or [
            eid for eid, art in articles if art.startswith(wanted + ".")
        ]
        return sorted((self._summary(e) for e in found), key=lambda e: e.applies_from or 0)


def _reading_order(article_id: str) -> tuple[bool, list[int]]:
    """Sort key: B5.2 before B5.14, and articles before appendices."""
    return article_id.startswith("Appendix"), [int(n) for n in re.findall(r"\d+", article_id)]


def _chapter_id(eid: str) -> str:
    """'sporting:B5.2.2' -> 'sporting:B5'; a definition's is its appendix."""
    document, article = family(eid).split(":")[:2]
    return f"{document}:{article.split('.')[0]}"


def _is_definition(eid: str) -> bool:
    """Definitions share their appendix's article id ("sporting:Appendix B1:current-car")."""
    return ":" in eid.split(":", 1)[1]
