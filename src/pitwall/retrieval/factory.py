"""Build any retrieval setup by name, so evals and the API can switch with one string."""

from functools import cached_property

from pitwall.config import Settings
from pitwall.ingest.models import Chunk
from pitwall.retrieval.asked import load_asked, questions_for
from pitwall.retrieval.base import RetrievedChunk, Retriever, load_chunks
from pitwall.retrieval.bm25 import BM25Retriever
from pitwall.retrieval.glossary import GlossaryRetriever
from pitwall.retrieval.hybrid import VECTOR_WEIGHT, HybridRetriever, RerankRetriever
from pitwall.retrieval.models import Embedder, FastEmbedEmbedder, FastEmbedReranker, Reranker
from pitwall.retrieval.numbers import NamedArticles
from pitwall.retrieval.vector import QdrantIndex, VectorRetriever, open_index

SETUPS = ("bm25", "vector", "hybrid", "hybrid_rerank")
PLAIN = "_plain"  # suffix: search with the question's own words only, to measure the glossary


class RetrievalComponents:
    """Lazily builds shared pieces once (chunks, BM25, models, Qdrant) and assembles setups.

    Inject `embedder`, `reranker` or `index` to use fakes in tests.
    """

    def __init__(
        self,
        settings: Settings,
        chunks: list[Chunk] | None = None,
        embedder: Embedder | None = None,
        reranker: Reranker | None = None,
        index: QdrantIndex | None = None,
    ) -> None:
        self.settings = settings
        self._chunks, self._embedder, self._reranker, self._index = (
            chunks,
            embedder,
            reranker,
            index,
        )

    @cached_property
    def chunks(self) -> list[Chunk]:
        return self._chunks if self._chunks is not None else load_chunks(self.settings.chunks_path)

    @cached_property
    def searchable(self) -> list[Chunk]:
        """Without the future versions that only repeat another version: they would take a
        place in the results and add nothing. One with a number of its own is kept, so that it is
        found by that number."""
        return [c for c in self.chunks if c.same_as is None or c.family]

    @cached_property
    def embedder(self) -> Embedder:
        s = self.settings
        return self._embedder or FastEmbedEmbedder(s.embedding_model, *self._model_options)

    @cached_property
    def reranker(self) -> Reranker:
        s = self.settings
        return self._reranker or FastEmbedReranker(s.reranker_model, *self._model_options)

    @property
    def _model_options(self) -> tuple[str | None, int | None]:
        cache = self.settings.model_cache_dir
        return str(cache) if cache else None, self.settings.model_threads or None

    @cached_property
    def index(self) -> QdrantIndex:
        if self._index is not None:
            return self._index
        return open_index(self.settings)

    def build_index(self) -> int:
        """Embeds the rules, and the everyday questions that were written for them."""
        asked = questions_for(load_asked(self.settings.asked_path), self.searchable)
        return self.index.build(self.searchable, self.embedder, asked)

    @cached_property
    def bm25(self) -> BM25Retriever:
        return BM25Retriever(self.searchable)

    @cached_property
    def vector(self) -> VectorRetriever:
        return VectorRetriever(self.index, self.embedder, self.searchable)

    @property
    def hybrid(self) -> HybridRetriever:
        return HybridRetriever(
            [self.bm25, self.vector],
            candidates=self.settings.retrieval_candidates,
            weights=(1.0, VECTOR_WEIGHT),
        )

    def build(self, setup: str) -> Retriever:
        """`setup` is one of SETUPS; add "_plain" to leave out the glossary."""
        base = NamedArticles(self._base(setup.removesuffix(PLAIN)), self.searchable)
        return _Plain(base) if setup.endswith(PLAIN) else GlossaryRetriever(base)

    def _base(self, setup: str) -> Retriever:
        if setup == "bm25":
            return self.bm25
        if setup == "vector":
            return self.vector
        if setup == "hybrid":
            return self.hybrid
        if setup == "hybrid_rerank":
            return RerankRetriever(
                self.hybrid, self.reranker, candidates=self.settings.rerank_candidates
            )
        raise ValueError(f"unknown retrieval setup {setup!r}; choose from {', '.join(SETUPS)}")


class _Plain:
    """A setup without the glossary, under its own name in reports."""

    def __init__(self, base: Retriever) -> None:
        self.base = base
        self.name = f"{base.name}{PLAIN}"

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        return self.base.search(query, k=k)
