"""Build `web/public/atlas.json`: every regulation entry as a point in 3D, for the web app's scene.

    make atlas      (after `make ingest index`)

Positions are a 3D t-SNE of the embeddings the vector search uses, so entries that mean similar
things sit together. `lines` is how many lines of text an entry has: the scene draws one point
per line. The file holds ids, titles and numbers, no regulation text, and is committed, because
the web app is built without the PDFs or the index. It records the sha256 of the PDFs it came
from; a test fails when `data/sources.json` moves on without it.

scikit-learn is only needed here, so `make atlas` brings it in for this one command.
"""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np

from pitwall.ingest.chunker import is_table_rule, join_parts
from pitwall.ingest.models import Chunk
from pitwall.library import entry_id

ATLAS_PATH = Path("web/public/atlas.json")


def source_hashes(sources_path: Path) -> dict[str, str]:
    sources = json.loads(sources_path.read_text())
    return {s["key"]: s["sha256"] for s in sources["documents"]}


def count_lines(text: str) -> int:
    """Lines of the regulations: a table row is one, the rule under its headings is ours."""
    return sum(1 for line in text.splitlines() if line.strip() and not is_table_rule(line))


def chapter_of(chunk: Chunk) -> str:
    """The same chapters as the contents page: "ARTICLE C3: AERODYNAMIC COMPONENTS"."""
    if chunk.heading_path:
        return chunk.heading_path[0]
    return f"{chunk.article_id.upper()}: {chunk.title or ''}".rstrip(": ")


def normalise(points: np.ndarray) -> np.ndarray:
    """Centre on the origin and scale so 98% of points fall inside the unit ball."""
    centred = points - np.median(points, axis=0)
    radius = np.percentile(np.linalg.norm(centred, axis=1), 98)
    return centred / (radius or 1.0)


def project(vectors: np.ndarray) -> np.ndarray:
    from sklearn.manifold import TSNE

    tsne = TSNE(n_components=3, metric="cosine", init="random", perplexity=24, random_state=7)
    return normalise(tsne.fit_transform(vectors))


def build(
    chunks: Sequence[Chunk],
    vectors: Mapping[str, Sequence[float]],
    sources: Mapping[str, str],
    project=project,
) -> dict:
    groups: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        groups.setdefault(entry_id(chunk), []).append(chunk)
    means = np.array([np.mean([vectors[c.chunk_id] for c in g], axis=0) for g in groups.values()])
    positions = project(means)

    chapters: dict[tuple[str, str], int] = {}
    entries = []
    for (eid, group), xyz in zip(groups.items(), positions, strict=True):
        first = group[0]
        chapter = chapters.setdefault((first.document, chapter_of(first)), len(chapters))
        lines = count_lines(join_parts([c.text for c in group]))
        entries.append([eid, first.title or "", chapter, lines, *(round(float(v), 3) for v in xyz)])
    return {"sources": dict(sources), "chapters": [list(c) for c in chapters], "entries": entries}


def main() -> None:
    from pitwall.config import get_settings
    from pitwall.retrieval.vector import qdrant_client

    settings = get_settings()
    lines = settings.chunks_path.read_text().splitlines()
    chunks = [Chunk.model_validate_json(line) for line in lines]
    client = qdrant_client(settings)
    points, _ = client.scroll(
        settings.qdrant_collection,
        limit=client.count(settings.qdrant_collection).count,
        with_vectors=True,
        with_payload=["chunk_id", "item"],
    )
    # list items have vectors of their own; an entry's place comes from its whole text
    vectors = {p.payload["chunk_id"]: p.vector for p in points if "item" not in p.payload}
    by_entry = {}
    for chunk in chunks:
        if chunk.chunk_id in vectors:
            by_entry.setdefault(entry_id(chunk), vectors[chunk.chunk_id])
    for chunk in chunks:  # a restored rule isn't indexed twice: it sits where its twin does
        if chunk.same_as:
            vectors.setdefault(chunk.chunk_id, by_entry[chunk.same_as])
    atlas = build(chunks, vectors, source_hashes(settings.sources_path))
    ATLAS_PATH.write_text(json.dumps(atlas, ensure_ascii=False, separators=(",", ":")) + "\n")
    total = sum(e[3] for e in atlas["entries"])
    print(f"{ATLAS_PATH}: {len(atlas['entries'])} entries, {total} lines")


if __name__ == "__main__":
    main()
