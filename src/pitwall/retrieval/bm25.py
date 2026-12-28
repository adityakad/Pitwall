"""Lexical retrieval: BM25 over stemmed tokens, with article ids kept as single tokens."""

import re
from collections import Counter
from functools import lru_cache

from py_rust_stemmers import SnowballStemmer
from rank_bm25 import BM25Okapi

from pitwall.abbreviations import Abbreviations
from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import RetrievedChunk, index_text
from pitwall.retrieval.seasons import Seasons, without_years

_TOKEN = re.compile(r"[a-f]\d+(?:\.\d+)+|[a-z0-9]+(?:\.\d+)?")
_STOPWORDS = frozenset(
    """
    a an and are as at be by can do does for from has have how i if in is it its may of on or
    s that the their them there these they this to was what when where which who will with
    """.split()  # noqa: SIM905  (easier to read than a 50-item list)
)
_stemmer = SnowballStemmer("english")


def stem(word: str) -> str:
    return _stemmer.stem_word(word)


@lru_cache(maxsize=20_000)
def _term(word: str) -> str:
    """What a word is searched by; "" if it isn't. Kept, as the same few thousand words come back
    in every article: the index is built three times as fast, and holds one copy of each."""
    if word in _STOPWORDS:
        return ""
    return word if any(c.isdigit() for c in word) else stem(word)


def tokenize(text: str) -> list[str]:
    """'Tyres used in B6.3.2?' -> ['tyre', 'use', 'b6.3.2']."""
    return [term for word in _TOKEN.findall(text.lower()) if (term := _term(word))]


class _Index(BM25Okapi):
    """BM25 over some of the texts. How rare a word is, and how long a text usually is, are
    counted among these alone; the counted words are shared, to save memory."""

    def _initialize(self, corpus: list[Counter[str]]) -> dict[str, int]:
        self.doc_freqs = corpus
        self.doc_len = [words.total() for words in corpus]
        self.corpus_size = len(corpus)
        self.avgdl = sum(self.doc_len) / self.corpus_size
        return Counter(word for words in corpus for word in words)


class BM25Retriever:
    name = "bm25"

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        self._words = [Counter(tokenize(index_text(c))) for c in chunks]
        self._seasons = Seasons(chunks)
        self._abbreviations = Abbreviations(chunks)
        self._indexes: dict[int, tuple[list[Chunk], _Index]] = {}

    def _season(self, year: int) -> tuple[list[Chunk], _Index]:
        if year not in self._indexes:
            rules = self._seasons.rules(year)
            kept = [
                (c, words)
                for c, words in zip(self.chunks, self._words, strict=True)
                if c.chunk_id in rules
            ]
            self._indexes[year] = [c for c, _ in kept], _Index([words for _, words in kept])
        return self._indexes[year]

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        words = without_years(query)
        # "demonstration events": the rule about them only says "DE"
        tokens = tokenize(" ".join([words, *self._abbreviations.short_for(words)]))
        if not tokens or not self.chunks:
            return []
        chunks, index = self._season(self._seasons.asked(query))
        scores = index.get_scores(tokens)
        top = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [
            RetrievedChunk(
                chunk=chunks[i], score=float(scores[i]), scores={"bm25": float(scores[i])}
            )
            for i in top
            if scores[i] > 0
        ]
