"""Build any retrieval setup by name, so evals and the API can switch with one string."""

from functools import cached_property

from pitwall.config import Settings
from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import Retriever, load_chunks
from pitwall.retrieval.bm25 import BM25Retriever
from pitwall.retrieval.hybrid import HybridRetriever, RerankRetriever
from pitwall.retrieval.models import Embedder, FastEmbedEmbedder, FastEmbedReranker, Reranker
from pitwall.retrieval.vector import QdrantIndex, VectorRetriever, qdrant_client

SETUPS = ("bm25", "vector", "hybrid", "hybrid_rerank")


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
    def embedder(self) -> Embedder:
        cache = str(self.settings.model_cache_dir) if self.settings.model_cache_dir else None
        return self._embedder or FastEmbedEmbedder(self.settings.embedding_model, cache)

    @cached_property
    def reranker(self) -> Reranker:
        cache = str(self.settings.model_cache_dir) if self.settings.model_cache_dir else None
        return self._reranker or FastEmbedReranker(self.settings.reranker_model, cache)

    @cached_property
    def index(self) -> QdrantIndex:
        if self._index is not None:
            return self._index
        return QdrantIndex(qdrant_client(self.settings), self.settings.qdrant_collection)

    @cached_property
    def bm25(self) -> BM25Retriever:
        return BM25Retriever(self.chunks)

    @cached_property
    def vector(self) -> VectorRetriever:
        return VectorRetriever(self.index, self.embedder)

    def build(self, setup: str) -> Retriever:
        n = self.settings.retrieval_candidates
        if setup == "bm25":
            return self.bm25
        if setup == "vector":
            return self.vector
        if setup == "hybrid":
            return HybridRetriever([self.bm25, self.vector], candidates=n)
        if setup == "hybrid_rerank":
            return RerankRetriever(
                HybridRetriever([self.bm25, self.vector], candidates=n), self.reranker, candidates=n
            )
        raise ValueError(f"unknown retrieval setup {setup!r}; choose from {', '.join(SETUPS)}")
