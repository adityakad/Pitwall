"""Shared types for every retrieval setup."""

from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from pitwall.ingest.changes import EARLIEST, season
from pitwall.ingest.models import Chunk


class RetrievedChunk(BaseModel):
    chunk: Chunk
    score: float = Field(
        description="Score of the setup that produced this result (higher is better)."
    )
    scores: dict[str, float] = Field(
        default_factory=dict,
        description="Per-stage scores, e.g. {'bm25': 12.1, 'vector': 0.83, 'rrf': 0.03}.",
    )
    ranks: dict[str, int] = Field(
        default_factory=dict,
        description="Place in each stage's list, best first: {'bm25': 4, 'vector': 1, 'rrf': 1}.",
    )
    added: Literal["named", "related", "meaning", "other_year", "section"] | None = Field(
        default=None,
        description="Not here for its place in the results: the question names the article, or it "
        "is read with one that was found (see NamedArticles and Context).",
    )

    abbreviations: dict[str, str] = Field(
        default_factory=dict,
        description="Those its text uses, by the rulebook's own names: {'TTCS': 'Total Time "
        "Classified Session'}. Set by Context.",
    )
    refers_to: dict[str, str] = Field(
        default_factory=dict,
        description="Headings of the articles its text names: {'B8.2': 'Power Unit Limitations & "
        "Usage'}. Set by Context.",
    )

    @property
    def found(self) -> bool:
        """By the search or by its number in the question, not because another one needs it."""
        return self.added in (None, "named")


class Retriever(Protocol):
    """Every setup (bm25, vector, hybrid, hybrid_rerank) answers the same call."""

    name: str

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]: ...


def summarize(hits: list[RetrievedChunk], n: int = 10) -> list[dict]:
    """Compact view of a ranking for traces: ids and scores, not the text."""
    return [
        {"article_id": h.chunk.article_id, "chunk_id": h.chunk.chunk_id, "score": round(h.score, 4)}
        for h in hits[:n]
    ]


def index_text(chunk: Chunk) -> str:
    """Text that BM25, the embedder and the reranker see: headings give context to short clauses."""
    path = chunk.heading_path[2:] if chunk.announced else chunk.heading_path
    head = " > ".join(path)
    title = f"{chunk.article_id} {chunk.title}" if chunk.title else chunk.article_id
    return "\n".join(filter(None, (head, title, _seasons(chunk), chunk.text)))


def _seasons(chunk: Chunk) -> str:
    """The year this text came in, or is to: "What changes in 2028?" can find it by that, and
    "What changed in 2027?" too, once that is the season in force."""
    if (start := season(chunk)) > EARLIEST and not chunk.past:
        only = " only" if chunk.applies_until == start else ""
        return f"(Approved change applying from {start}{only})"
    again = [c.year for c in chunk.changes if c.kind == "restored"]
    return f"(Applies again from {again[0]})" if again else ""


def load_chunks(path: Path) -> list[Chunk]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `make download ingest` first.")
    with path.open() as fh:
        return [Chunk.model_validate_json(line) for line in fh if line.strip()]
