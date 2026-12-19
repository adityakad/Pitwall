"""Combine retrievers with reciprocal rank fusion, and rerank with a cross-encoder."""

from collections.abc import Sequence

from pitwall.retrieval.base import RetrievedChunk, Retriever, index_text, summarize
from pitwall.retrieval.models import Reranker
from pitwall.tracing import span

RRF_K = 60  # standard constant from Cormack et al. (2009)


def reciprocal_rank_fusion(
    rankings: Sequence[list[RetrievedChunk]], rrf_k: int = RRF_K
) -> list[RetrievedChunk]:
    """score(d) = sum over rankings of 1 / (rrf_k + rank(d)). Rank-based, so BM25 and cosine
    scores need no normalisation. Keeps each stage's own scores for tracing."""
    fused: dict[str, RetrievedChunk] = {}
    totals: dict[str, float] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            cid = hit.chunk.chunk_id
            totals[cid] = totals.get(cid, 0.0) + 1.0 / (rrf_k + rank)
            if cid in fused:
                fused[cid].scores.update(hit.scores)
            else:
                fused[cid] = RetrievedChunk(chunk=hit.chunk, score=0.0, scores=dict(hit.scores))
    for cid, hit in fused.items():
        hit.score = totals[cid]
        hit.scores["rrf"] = totals[cid]
    return sorted(fused.values(), key=lambda h: h.score, reverse=True)


class HybridRetriever:
    name = "hybrid"

    def __init__(self, retrievers: Sequence[Retriever], candidates: int = 30) -> None:
        self.retrievers = list(retrievers)
        self.candidates = candidates

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        rankings = []
        for retriever in self.retrievers:
            with span(retriever.name, as_type="retriever", input={"query": query}) as obs:
                ranking = retriever.search(query, k=max(k, self.candidates))
                obs.update(output=summarize(ranking), metadata={"n": len(ranking)})
            rankings.append(ranking)
        return reciprocal_rank_fusion(rankings)[:k]


class RerankRetriever:
    """Take `candidates` results from a first-stage retriever, re-score with a cross-encoder."""

    def __init__(self, base: Retriever, reranker: Reranker, candidates: int = 30) -> None:
        self.base = base
        self.reranker = reranker
        self.candidates = candidates
        self.name = f"{base.name}_rerank"

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        with span(self.base.name, as_type="retriever", input={"query": query}) as obs:
            hits = self.base.search(query, k=max(k, self.candidates))
            obs.update(output=summarize(hits), metadata={"n": len(hits)})
        if not hits:
            return []
        with span("rerank", input={"query": query, "candidates": len(hits)}) as obs:
            scores = self.reranker.score(query, [index_text(h.chunk) for h in hits])
            for hit, score in zip(hits, scores, strict=True):
                hit.scores["rerank"] = score
                hit.score = score
            ranked = sorted(hits, key=lambda h: h.score, reverse=True)[:k]
            obs.update(output=summarize(ranked))
        return ranked
