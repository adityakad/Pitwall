from pydantic import BaseModel, Field


class DocumentInfo(BaseModel):
    """Identity of one regulation PDF, read from its cover page."""

    key: str = Field(description="Stable short key, e.g. 'sporting' or 'technical'.")
    section: str = Field(description="FIA section letter, e.g. 'B'.")
    title: str = Field(description="e.g. '2026 F1 Regulations - Section B [Sporting]'.")
    issue: str = Field(description="e.g. 'Issue 09'.")
    date: str | None = Field(default=None, description="Publication date as printed, dd/mm/yyyy.")
    filename: str


class Page(BaseModel):
    number: int = Field(description="1-based PDF page number (use for #page= links).")
    text: str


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
        default=None, description="Set for approved future changes (Appendix B5): first year."
    )
    part: int = 1
    total_parts: int = 1
    text: str = Field(description="Verbatim regulation text (page headers removed).")

    def citation(self) -> str:
        label = f" ({self.title})" if self.title else ""
        future = f", from {self.applies_from}" if self.applies_from else ""
        return f"{self.document_title}, Art. {self.article_id}{label}, p.{self.page_start}{future}"
