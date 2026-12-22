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

from pydantic import BaseModel, Field

from pitwall.ingest.chunker import join_parts, without_table_marks
from pitwall.ingest.models import Change, Chunk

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
    changes: list[Change] = Field(
        default_factory=list,
        description="What the approved changes to this article do, compared text against text.",
    )
    same_as: str | None = Field(
        default=None, description="Id of the version this one repeats word for word, if any."
    )
    previous: EntrySummary | None = None
    next: EntrySummary | None = None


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
        url = self._pdf_urls.get(first.document)
        return Entry(
            **self._summary(eid).model_dump(),
            document_title=first.document_title,
            issue=first.issue,
            heading_path=first.heading_path,
            page_end=last.page_end,
            text=join_parts([p.text for p in parts]),
            pdf_url=f"{url}#page={first.page_start}" if url else None,
            versions=[self._summary(s) for s in siblings if s != eid],
            changes=first.changes,
            same_as=first.same_as,
            previous=self._summary(order[i - 1]) if i > 0 else None,
            next=self._summary(order[i + 1]) if i + 1 < len(order) else None,
        )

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


def _is_definition(eid: str) -> bool:
    """Definitions share their appendix's article id ("sporting:Appendix B1:current-car")."""
    return ":" in eid.split(":", 1)[1]
