"""Shared types for every retrieval setup."""

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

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
    head = " > ".join(chunk.heading_path)
    title = f"{chunk.article_id} {chunk.title}" if chunk.title else chunk.article_id
    future = f"(Approved change applying from {chunk.applies_from})\n" if chunk.applies_from else ""
    return f"{head}\n{title}\n{future}{chunk.text}" if head else f"{title}\n{future}{chunk.text}"


def load_chunks(path: Path) -> list[Chunk]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `make download ingest` first.")
    with path.open() as fh:
        return [Chunk.model_validate_json(line) for line in fh if line.strip()]
