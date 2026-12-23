"""An article named in the question ("What does B8.2.9 say?") comes first in the results.

An article's number tells meaning search nothing, and word search only finds it as one word among
others. The FIA also reuses numbers: B8.2.7 is another rule in the 2027 rulebook than in 2026's,
so a number means the article that has it in the season asked about, and the one that has it now
comes after it: whoever asks may know the number from there.
"""

import re
from collections import defaultdict
from collections.abc import Iterable

from pitwall.ingest.changes import family_of
from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import RetrievedChunk, Retriever
from pitwall.retrieval.seasons import Seasons, in_force

_NUMBER = re.compile(r"\b([A-F]\d{1,2}(?:\.\d{1,2})+)(?![\d.]*\d)", re.IGNORECASE)


def articles_named(question: str) -> list[str]:
    return list(dict.fromkeys(n.upper() for n in _NUMBER.findall(question)))


class NamedArticles:
    """Puts the articles a question names before what the search finds."""

    def __init__(self, base: Retriever, chunks: Iterable[Chunk]) -> None:
        self.base = base
        self.name = base.name
        chunks = list(chunks)
        self._seasons = Seasons(chunks)
        self._chunks: dict[str, list[Chunk]] = defaultdict(list)
        for chunk in chunks:
            number = chunk.article_id.upper()
            while "." in number:  # C3.10 has no text of its own: it stands for its clauses
                self._chunks[number].append(chunk)
                number = number.rsplit(".", 1)[0]

    def _named(self, number: str, year: int) -> list[Chunk]:
        chunks = self._chunks.get(number, [])
        chunks = [c for c in chunks if c.article_id.upper() == number] or chunks
        now = self._seasons.asked("")
        there = [c for c in chunks if in_force(c, year)]
        families = {family_of(c) for c in there}
        return there + [c for c in chunks if in_force(c, now) and family_of(c) not in families]

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        hits = self.base.search(query, k=k)
        if not (numbers := articles_named(query)):
            return hits
        year = self._seasons.asked(query)
        found = {hit.chunk.chunk_id: hit for hit in hits}
        best = hits[0].score if hits else 1.0
        named = []
        for number in numbers:
            for chunk in self._named(number, year)[:k]:
                hit = found.pop(chunk.chunk_id, None) or RetrievedChunk(chunk=chunk, score=best)
                named.append(hit.model_copy(update={"score": best, "added": "named"}))
        return [*named, *found.values()][:k]
