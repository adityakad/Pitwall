"""Lexical retrieval: BM25 over stemmed tokens, with article ids kept as single tokens."""

import re

from py_rust_stemmers import SnowballStemmer
from rank_bm25 import BM25Okapi

from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import RetrievedChunk, index_text

_TOKEN = re.compile(r"[a-f]\d+(?:\.\d+)+|[a-z0-9]+(?:\.\d+)?")
_STOPWORDS = frozenset(
    """
    a an and are as at be by can do does for from has have how i if in is it its may of on or
    s that the their them there these they this to was what when where which who will with
    """.split()  # noqa: SIM905  (easier to read than a 50-item list)
)
_stemmer = SnowballStemmer("english")


def tokenize(text: str) -> list[str]:
    """'Tyres used in B6.3.2?' -> ['tyre', 'use', 'b6.3.2']."""
    tokens = []
    for token in _TOKEN.findall(text.lower()):
        if token in _STOPWORDS:
            continue
        tokens.append(token if any(c.isdigit() for c in token) else _stemmer.stem_word(token))
    return tokens


class BM25Retriever:
    name = "bm25"

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        self._bm25 = BM25Okapi([tokenize(index_text(c)) for c in chunks])

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        tokens = tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        top = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [
            RetrievedChunk(
                chunk=self.chunks[i], score=float(scores[i]), scores={"bm25": float(scores[i])}
            )
            for i in top
            if scores[i] > 0
        ]
