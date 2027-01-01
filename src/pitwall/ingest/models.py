from typing import Literal

from pydantic import BaseModel, Field


class DocumentInfo(BaseModel):
    """Identity of one regulation PDF, read from its cover page."""

    key: str = Field(description="Stable short key, see pitwall.ingest.sections.")
    section: str = Field(description="FIA section letter, e.g. 'B'.")
    title: str = Field(description="e.g. '2026 F1 Regulations - Section B [Sporting]'.")
    issue: str = Field(description="e.g. 'Issue 09'.")
    date: str | None = Field(default=None, description="Publication date as printed, dd/mm/yyyy.")
    filename: str

    @property
    def season(self) -> int:
        return int(self.title[:4])


class Page(BaseModel):
    number: int = Field(description="1-based PDF page number (use for #page= links).")
    text: str
    struck: str = Field(default="", description="Text the page shows crossed out: not a rule.")


class DeletedRule(BaseModel):
    """A whole rule the FIA has crossed out. The PDF still shows it, so people ask about it."""

    article_id: str = Field(description="The number it had. Another rule may use it now.")
    title: str
    text: str = Field(description="Its opening paragraph, to recognise it by. Not a rule.")
    document: str = Field(description="DocumentInfo.key")
    issue: str
    season: int | None = Field(
        default=None, description="Of the rulebook that shows it, if that isn't the current one."
    )
    page: int = Field(description="1-based PDF page it is shown on.")
    pdf_url: str | None = None
    number_now: str | None = Field(
        default=None, description="Title of the current rule with the same number, if any."
    )


class Change(BaseModel):
    """One approved change to an article, compared with the text in force before it."""

    year: int = Field(description="First season it applies to.")
    until: int | None = Field(default=None, description="Last season, if it is replaced again.")
    kind: Literal["amended", "new", "restored", "moved", "removed"] = Field(
        description="'restored': the article goes back to an earlier text. 'moved': the same "
        "words under another number. 'removed': not in that season's rulebook."
    )
    entry_id: str = Field(
        description="Entry holding the text that applies from `year` (or the one that is removed)."
    )
    merged_into: str | None = Field(
        default=None, description="Entry that takes over most of a removed article's text."
    )
    summary: str = Field(default="", description="The edits, in the regulations' own words.")


class Edit(BaseModel):
    """One place where a text differs from the version before it. Positions count the text's
    characters without whitespace, so they hold however the text is wrapped or laid out."""

    at: int = Field(description="Characters of the text before the edit.")
    added: int = Field(description="How many characters from there on are new.")
    removed: str = Field(default="", description="What the earlier version said here.")


class Chunk(BaseModel):
    """One retrievable, citable unit of regulation text."""

    chunk_id: str = Field(
        description="Unique id, e.g. 'sporting:B1.7.4' or 'sporting:B2.5.2@2027#2'."
    )
    document: str = Field(description="DocumentInfo.key")
    document_title: str
    issue: str
    article_id: str = Field(description="What a citation shows: 'B1.7.4', 'C3', 'Appendix C1'.")
    title: str | None = Field(
        default=None, description="Own heading, else the nearest ancestor's (or the defined term)."
    )
    heading_path: list[str] = Field(default_factory=list, description="Ancestor headings.")
    page_start: int
    page_end: int
    applies_from: int | None = Field(
        default=None,
        description="Set for a text that isn't in force now, but in a later season or an "
        "earlier one: the first it applies to.",
    )
    applies_until: int | None = Field(
        default=None, description="Last season this text applies to, if an approved change ends it."
    )
    past: bool = Field(default=False, description="An earlier season's text: no longer in force.")
    family: str | None = Field(
        default=None,
        description="Entry this is another season's version of, where its number doesn't say so: "
        "'sporting:B8.2.9' for 'sporting:B8.2.7@2027'.",
    )
    same_in: int | None = Field(
        default=None,
        description="Another season whose rulebook has this text word for word: the next one, or "
        "the one before.",
    )
    same_as: str | None = Field(
        default=None,
        description="Entry with the same rule word for word, so this one is left out of search.",
    )
    changes: list[Change] = Field(
        default_factory=list, description="Every approved change to this article, oldest first."
    )
    part: int = 1
    total_parts: int = 1
    text: str = Field(description="Verbatim regulation text (page headers removed).")

    @property
    def again_from(self) -> int | None:
        """The season from which this text, now over, is the rule again."""
        return next((c.year for c in self.changes if self.past and c.kind == "restored"), None)

    @property
    def is_definition(self) -> bool:
        """A term and its meaning, such as "sporting:Appendix B1:current-car"."""
        return ":" in self.chunk_id.partition(":")[2]

    @property
    def announced(self) -> bool:
        """Printed ahead of its season, in an appendix under "Changes for 2028"."""
        return len(self.heading_path) > 1 and self.heading_path[1].startswith("Changes for ")

    def citation(self) -> str:
        label = f" ({self.title})" if self.title else ""
        future = f", from {self.applies_from}" if self.applies_from else ""
        return f"{self.document_title}, Art. {self.article_id}{label}, p.{self.page_start}{future}"
