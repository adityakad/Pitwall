"""Dense retrieval: chunk embeddings stored in Qdrant (a server, or inside this process)."""

import uuid
from collections.abc import Container, Mapping, Sequence
from pathlib import Path
from threading import Lock

import numpy as np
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
# The same for the everyday questions written for a rule (see asked.py): a question is more like
# other questions than like a rule.
ASKED_HANDICAP = 0.03
WHOLE = -1  # the "item" of a vector that stands for the whole chunk
ASKED = -2  # and of the one for its questions
# Vectors looked at for each result: a chunk can have many, and some are of another season.
REACH = 5

_NAMESPACE = uuid.UUID("6f1d3c52-6a6e-4a59-9d55-3b6f0f7c1a10")


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, chunk_id))


def open_index(settings: Settings) -> "QdrantIndex":
    """QDRANT_URL set -> Qdrant server (Docker / Cloud); unset -> Qdrant inside this process, with
    its vectors in a file."""
    if settings.qdrant_url:
        key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
        client = QdrantClient(url=settings.qdrant_url, api_key=key)
        return QdrantIndex(client, settings.qdrant_collection)
    file = settings.qdrant_path / f"{settings.qdrant_collection}.npz"
    return QdrantIndex(QdrantClient(":memory:"), settings.qdrant_collection, file)


_HANDICAPS = {WHOLE: 0.0, ASKED: ASKED_HANDICAP}


class QdrantIndex:
    """One vector per chunk, one per item of a list, and one for all the everyday questions written
    for the chunk: one for each of them found no more, and needs three times the memory. Next to
    each is only the chunk's id: Qdrant in this process keeps everything in memory, and the app has
    the texts there already.

    `file` keeps the vectors when there is no server. Qdrant can keep them on disk itself, but
    opening that left some 90 MB of memory behind that Python can't give back, too much for a
    512 MB host. Read from here, in small batches, they need about 25 MB."""

    def __init__(self, client: QdrantClient, collection: str, file: Path | None = None) -> None:
        self.client = client
        self.collection = collection
        self.file = file
        if file and file.exists():
            with np.load(file) as saved:
                self._fill(saved["chunk_ids"], saved["items"], saved["vectors"])

    def build(
        self,
        chunks: list[Chunk],
        embedder: Embedder,
        asked: Mapping[str, Sequence[str]] | None = None,
        batch_size: int = 128,
    ) -> int:
        """Embed the chunks and (re)create the collection. `asked`: questions by chunk id."""
        entries = [(c.chunk_id, WHOLE, index_text(c)) for c in chunks]
        entries += [(c.chunk_id, n, text) for c in chunks for n, text in enumerate(list_items(c))]
        entries += [(chunk_id, ASKED, "\n".join(asked[chunk_id])) for chunk_id in asked or ()]
        entries.sort(key=lambda e: len(e[2]))  # similar lengths together: far less padding
        vectors = np.empty((len(entries), embedder.dim), dtype=np.float32)
        for start in range(0, len(entries), batch_size):
            texts = [text for _, _, text in entries[start : start + batch_size]]
            vectors[start : start + batch_size] = embedder.embed_documents(texts)
        chunk_ids = np.array([chunk_id for chunk_id, _, _ in entries], dtype=np.str_)
        items = np.array([item for _, item, _ in entries], dtype=np.int32)
        self._fill(chunk_ids, items, vectors)
        if self.file:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            np.savez(self.file, chunk_ids=chunk_ids, items=items, vectors=vectors)
        return self.count()

    def _fill(
        self, chunk_ids: np.ndarray, items: np.ndarray, vectors: np.ndarray, batch_size: int = 256
    ) -> None:
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(
                size=vectors.shape[1], distance=models.Distance.COSINE
            ),
        )
        for start in range(0, len(vectors), batch_size):
            batch = slice(start, start + batch_size)
            names = list(zip(chunk_ids[batch].tolist(), items[batch].tolist(), strict=True))
            self.client.upload_collection(
                self.collection,
                vectors=vectors[batch],
                ids=[point_id(c if item == WHOLE else f"{c}/{item}") for c, item in names],
                payload=[{"chunk_id": c, "item": item} for c, item in names],
                wait=True,
            )

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection).count

    def vectors(self) -> dict[str, list[float]]:
        """The vector of each whole chunk, by its id."""
        points, _ = self.client.scroll(self.collection, limit=self.count(), with_vectors=True)
        return {p.payload["chunk_id"]: p.vector for p in points if p.payload["item"] == WHOLE}

    def search(self, vector: list[float], k: int, among: Container[str]) -> list[tuple[str, float]]:
        """Ids of the k best chunks, each scored by its best match: the whole text, one item or
        its questions. `among`: only these chunk ids count."""
        points = self.client.query_points(
            self.collection, query=vector, limit=REACH * k, with_payload=True
        ).points
        best: dict[str, float] = {}
        for p in points:
            score = p.score - _HANDICAPS.get(p.payload["item"], ITEM_HANDICAP)
            chunk_id = p.payload["chunk_id"]
            if chunk_id not in among:
                continue
            best[chunk_id] = max(score, best.get(chunk_id, score))
        return sorted(best.items(), key=lambda b: b[1], reverse=True)[:k]


class VectorRetriever:
    name = "vector"

    def __init__(self, index: QdrantIndex, embedder: Embedder, chunks: list[Chunk]) -> None:
        if index.count() == 0:
            raise RuntimeError(
                f"Qdrant collection '{index.collection}' is empty. Run `make index` first."
            )
        self.index = index
        self.embedder = embedder
        self._chunks = {c.chunk_id: c for c in chunks}
        self._seasons = Seasons(chunks)
        # One at a time: each search needs memory of its own, and a small host has no second
        # processor to make several at once any faster.
        self._turn = Lock()

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        rules = self._seasons.rules(self._seasons.asked(query))
        vector = self.embedder.embed_query(without_years(query))
        with self._turn:
            hits = self.index.search(vector, k, among=rules)
        return [
            RetrievedChunk(chunk=self._chunks[c], score=s, scores={"vector": s}) for c, s in hits
        ]
