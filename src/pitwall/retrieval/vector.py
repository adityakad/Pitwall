"""Dense retrieval: chunk embeddings stored in Qdrant (server, or embedded local mode)."""

import uuid

from qdrant_client import QdrantClient, models

from pitwall.config import Settings
from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import RetrievedChunk, index_text
from pitwall.retrieval.models import Embedder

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
        """(Re)create the collection and upsert every chunk with its embedding."""
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(size=embedder.dim, distance=models.Distance.COSINE),
        )
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            vectors = embedder.embed_documents([index_text(c) for c in batch])
            self.client.upsert(
                self.collection,
                points=[
                    models.PointStruct(id=point_id(c.chunk_id), vector=v, payload=c.model_dump())
                    for c, v in zip(batch, vectors, strict=True)
                ],
            )
        return self.count()

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection).count

    def search(self, vector: list[float], k: int) -> list[tuple[Chunk, float]]:
        points = self.client.query_points(
            self.collection, query=vector, limit=k, with_payload=True
        ).points
        return [(Chunk.model_validate(p.payload), p.score) for p in points]


class VectorRetriever:
    name = "vector"

    def __init__(self, index: QdrantIndex, embedder: Embedder) -> None:
        if index.count() == 0:
            raise RuntimeError(
                f"Qdrant collection '{index.collection}' is empty. Run `make index` first."
            )
        self.index = index
        self.embedder = embedder

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        hits = self.index.search(self.embedder.embed_query(query), k)
        return [RetrievedChunk(chunk=c, score=s, scores={"vector": s}) for c, s in hits]
