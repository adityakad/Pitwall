"""Combine retrievers with reciprocal rank fusion, and rerank with a cross-encoder."""

from collections.abc import Sequence

from pitwall.retrieval.base import RetrievedChunk, Retriever, index_text, summarize
from pitwall.retrieval.models import Reranker
from pitwall.tracing import span

# The usual constant is 60 (Cormack et al., 2009). With only two rankings that lets an article
# both searches place around 30th beat one that a single search places first. Measured on the
# eval questions, 10 is better, with the embeddings counting for half as much again as BM25.
RRF_K = 10
VECTOR_WEIGHT = 1.5


def reciprocal_rank_fusion(
    rankings: Sequence[list[RetrievedChunk]],
    rrf_k: int = RRF_K,
    weights: Sequence[float] | None = None,
) -> list[RetrievedChunk]:
    """score(d) = sum over rankings of weight / (rrf_k + rank(d)). Rank-based, so BM25 and
    cosine scores need no normalisation. Keeps each stage's own scores for tracing."""
    fused: dict[str, RetrievedChunk] = {}
    totals: dict[str, float] = {}
    for ranking, weight in zip(rankings, weights or [1.0] * len(rankings), strict=True):
        for rank, hit in enumerate(ranking, start=1):
            cid = hit.chunk.chunk_id
            totals[cid] = totals.get(cid, 0.0) + weight / (rrf_k + rank)
            if cid not in fused:
                fused[cid] = RetrievedChunk(chunk=hit.chunk, score=0.0)
            fused[cid].scores.update(hit.scores)
            fused[cid].ranks.update(dict.fromkeys(hit.scores, rank))
    for cid, hit in fused.items():
        hit.score = totals[cid]
        hit.scores["rrf"] = totals[cid]
    return _ranked(list(fused.values()), "rrf")


def merge_searches(rankings: Sequence[list[RetrievedChunk]]) -> list[RetrievedChunk]:
    """The results of several searches for one question, worded differently. Each result keeps its
    best place and its best score of any of them."""
    merged: dict[str, RetrievedChunk] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            share = 1 / (RRF_K + rank)
            if (seen := merged.get(hit.chunk.chunk_id)) is None:
                merged[hit.chunk.chunk_id] = hit.model_copy(
                    update={"score": share, "scores": dict(hit.scores), "ranks": dict(hit.ranks)}
                )
                continue
            seen.score += share
            for stage, score in hit.scores.items():
                seen.scores[stage] = max(score, seen.scores.get(stage, score))
            for stage, place in hit.ranks.items():
                seen.ranks[stage] = min(place, seen.ranks.get(stage, place))
    return sorted(merged.values(), key=lambda h: h.score, reverse=True)


def _ranked(hits: list[RetrievedChunk], stage: str) -> list[RetrievedChunk]:
    """Best first, each with its place."""
    hits = sorted(hits, key=lambda h: h.score, reverse=True)
    for rank, hit in enumerate(hits, start=1):
        hit.ranks[stage] = rank
    return hits


class HybridRetriever:
    name = "hybrid"

    def __init__(
        self,
        retrievers: Sequence[Retriever],
        candidates: int = 100,
        weights: Sequence[float] | None = None,
    ) -> None:
        self.retrievers = list(retrievers)
        self.candidates = candidates
        self.weights = weights

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        rankings = []
        for retriever in self.retrievers:
            with span(retriever.name, as_type="retriever", input={"query": query}) as obs:
                ranking = retriever.search(query, k=max(k, self.candidates))
                obs.update(output=summarize(ranking), metadata={"n": len(ranking)})
            rankings.append(ranking)
        return reciprocal_rank_fusion(rankings, weights=self.weights)[:k]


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
            ranked = _ranked(hits, "rerank")[:k]
            obs.update(output=summarize(ranked))
        return ranked
