"""Deterministic stand-ins for the ONNX models so retrieval tests need no downloads."""

import hashlib
import math

from pitwall.ingest.models import Chunk
from pitwall.retrieval.bm25 import tokenize


class HashEmbedder:
    """Bag of stemmed tokens hashed into `dim` buckets, L2-normalised."""

    name = "fake-hash"

    def __init__(self, dim: int = 64) -> None:
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in tokenize(text):
            vec[int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class OverlapReranker:
    """Fraction of query tokens present in the text."""

    name = "fake-overlap"

    def __init__(self) -> None:
        self.calls: list[int] = []

    def score(self, query: str, texts: list[str]) -> list[float]:
        self.calls.append(len(texts))
        q = set(tokenize(query))
        return [len(q & set(tokenize(t))) / (len(q) or 1) for t in texts]


def make_chunk(article_id: str, text: str, title: str | None = None, **kw) -> Chunk:
    return Chunk(
        chunk_id=kw.pop("chunk_id", f"sporting:{article_id}"),
        document=kw.pop("document", "sporting"),
        document_title=kw.pop("document_title", "2026 F1 Regulations - Section B [Sporting]"),
        issue=kw.pop("issue", "Issue 09"),
        article_id=article_id,
        title=title,
        heading_path=kw.pop("heading_path", []),
        page_start=kw.pop("page_start", 1),
        page_end=kw.pop("page_end", 1),
        text=text,
        **kw,
    )


CORPUS = [
    make_chunk(
        "B1.7.1",
        "During a Championship each Competitor may use a maximum of four (4) drivers in Races.",
        "Changes Of Driver",
    ),
    make_chunk(
        "B1.6.4",
        "In exceptional circumstances the Race Director may close the pit "
        "entry. A Stop-and-Go Penalty is imposed on any driver who enters the closed Pit "
        "Lane.",
        "Closing of the Pit Lane",
    ),
    make_chunk(
        "B6.1.1",
        "A single tyre supplier is appointed. Each driver receives dry-weather "
        "tyres, intermediate tyres and wet-weather tyres.",
        "Supply Of Tyres",
    ),
    make_chunk(
        "C2.3.3",
        "The distance between the planes XF = 0 and XR = 0 must be less than or equal to 3400mm.",
        "Wheelbase",
        chunk_id="technical:C2.3.3",
    ),
    make_chunk(
        "B5.2.2",
        "The Pit Lane exit will be opened forty (40) minutes before the start of "
        "the formation lap for reconnaissance laps.",
        "Reconnaissance Lap(s)",
    ),
    make_chunk(
        "B5.2.2",
        "The Pit Lane exit will be opened thirty (30) minutes before the start "
        "of the formation lap.",
        "Reconnaissance Lap(s)",
        chunk_id="sporting:B5.2.2@2027",
        applies_from=2027,
    ),
]
