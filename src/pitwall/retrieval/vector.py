"""Dense retrieval: chunk embeddings stored in Qdrant (server, or embedded local mode)."""

import uuid
from collections.abc import Container, Iterable

from qdrant_client import QdrantClient, models

from pitwall.config import Settings
from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import RetrievedChunk, index_text
from pitwall.retrieval.items import list_items
from pitwall.retrieval.models import Embedder
from pitwall.retrieval.seasons import Seasons, without_years

# A list item is short, so it scores a little higher than a whole article that fits as well.
# Taking this off keeps the two comparable (measured on the eval questions: 0.01-0.04 all work).
ITEM_HANDICAP = 0.02

_NAMESPACE = uuid.UUID("6f1d3c52-6a6e-4a59-9d55-3b6f0f7c1a10")


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, chunk_id))


def qdrant_client(settings: Settings) -> QdrantClient:
    """QDRANT_URL set -> Qdrant server (Docker / Cloud); unset -> embedded store on disk."""
    if settings.qdrant_url:
        key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
        return QdrantClient(url=settings.qdrant_url, api_key=key)
    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.qdrant_path))


class QdrantIndex:
    def __init__(self, client: QdrantClient, collection: str) -> None:
        self.client = client
        self.collection = collection

    def build(self, chunks: list[Chunk], embedder: Embedder, batch_size: int = 128) -> int:
        """(Re)create the collection: one embedding per chunk, and one per item of a list."""
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(size=embedder.dim, distance=models.Distance.COSINE),
        )
        entries = [(c, None, index_text(c)) for c in chunks]
        entries += [(c, n, text) for c in chunks for n, text in enumerate(list_items(c))]
        entries.sort(key=lambda e: len(e[2]))  # similar lengths together: far less padding
        for start in range(0, len(entries), batch_size):
            batch = entries[start : start + batch_size]
            vectors = embedder.embed_documents([text for _, _, text in batch])
            self.client.upsert(
                self.collection,
                points=[
                    models.PointStruct(
                        id=point_id(c.chunk_id if item is None else f"{c.chunk_id}/{item}"),
                        vector=vector,
                        payload=c.model_dump()
                        if item is None
                        else {"chunk_id": c.chunk_id, "item": item},
                    )
                    for (c, item, _), vector in zip(batch, vectors, strict=True)
                ],
            )
        return self.count()

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection).count

    def search(
        self, vector: list[float], k: int, among: Container[str] | None = None
    ) -> list[tuple[Chunk, float]]:
        """The k best chunks, each scored by its best match: the whole text or one item.
        `among`: only these chunk ids count."""
        points = self.client.query_points(
            self.collection, query=vector, limit=4 * k, with_payload=["chunk_id", "item"]
        ).points
        best: dict[str, float] = {}
        for p in points:
            score = p.score - (ITEM_HANDICAP if "item" in p.payload else 0.0)
            chunk_id = p.payload["chunk_id"]
            if among is not None and chunk_id not in among:
                continue
            best[chunk_id] = max(score, best.get(chunk_id, score))
        top = sorted(best, key=best.__getitem__, reverse=True)[:k]
        # Text only for the winners: copying it for every match costs far too much memory when
        # several people search at once.
        found = self.client.retrieve(self.collection, [point_id(c) for c in top])
        chunks = {p.payload["chunk_id"]: Chunk.model_validate(p.payload) for p in found}
        return [(chunks[c], best[c]) for c in top]


class VectorRetriever:
    name = "vector"

    def __init__(
        self, index: QdrantIndex, embedder: Embedder, chunks: Iterable[Chunk] = ()
    ) -> None:
        if index.count() == 0:
            raise RuntimeError(
                f"Qdrant collection '{index.collection}' is empty. Run `make index` first."
            )
        self.index = index
        self.embedder = embedder
        self._seasons = Seasons(chunks)

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        rules = self._seasons.rules(self._seasons.asked(query)) or None
        vector = self.embedder.embed_query(without_years(query))
        hits = self.index.search(vector, k, among=rules)
        return [RetrievedChunk(chunk=c, score=s, scores={"vector": s}) for c, s in hits]
