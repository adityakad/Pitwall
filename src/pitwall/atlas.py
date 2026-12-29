"""Build the web app's files about the whole rulebook, two of them from the embeddings the vector
search uses:

- `web/public/atlas.json`: every regulation entry as a point in 3D, for the scene
- `web/data/related.json`: for every entry, the rules closest to it in meaning
- `web/public/rulebook.json`: every rule by section and chapter (see pitwall.wall)
- `web/data/size.json`: how many lines they have, for text shown before the scene loads

    make atlas      (after `make ingest index`)

Positions are a 3D t-SNE of the embeddings, so entries that mean similar things sit together.
`lines` is how many lines of text an entry has: the scene draws one point per line. The files
hold ids, titles and numbers, no regulation text, and are committed, because the web app is built
without the PDFs or the index. They record the sha256 of the PDFs they came from; a test fails
when `data/sources.json` moves on without them.

scikit-learn is only needed here, so `make atlas` brings it in for this one command.
"""

import json
from collections.abc import Mapping, Sequence
from itertools import islice
from pathlib import Path

import numpy as np

from pitwall.ingest.changes import family_of
from pitwall.ingest.chunker import is_table_rule, join_parts
from pitwall.ingest.models import Chunk
from pitwall.library import Library, chapter_id, entry_id, without_year

ATLAS_PATH = Path("web/public/atlas.json")
RELATED_PATH = Path("web/data/related.json")
SIZE_PATH = Path("web/data/size.json")
RELATED = 5  # rules listed as closest in meaning


def source_hashes(sources_path: Path) -> dict[str, str]:
    sources = json.loads(sources_path.read_text())
    return {f"{s['key']}-{s['season']}": s["sha256"] for s in sources["documents"]}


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


def section_of(eid: str) -> str:
    """'sporting:B5.2.2' -> 'sporting:B5.2'. A definition is a section of its own: its
    neighbours in the appendix are only there by alphabet."""
    document, _, article = eid.partition(":")
    return f"{document}:{'.'.join(article.split('.')[:2])}"


def mean_vectors(
    groups: Mapping[str, list[Chunk]], vectors: Mapping[str, Sequence[float]]
) -> np.ndarray:
    """One vector per entry: long articles are stored in several parts."""
    return np.array([np.mean([vectors[c.chunk_id] for c in g], axis=0) for g in groups.values()])


def by_entry(chunks: Sequence[Chunk]) -> dict[str, list[Chunk]]:
    groups: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        groups.setdefault(entry_id(chunk), []).append(chunk)
    return groups


def related(
    chunks: Sequence[Chunk],
    vectors: Mapping[str, Sequence[float]],
    sources: Mapping[str, str],
) -> dict:
    """For each entry, in the atlas's order, the positions of the current rules closest to it.
    Rules of its own section are left out: a reader is already among them."""
    groups = by_entry(chunks)
    means = mean_vectors(groups, vectors)
    means = means - means.mean(axis=0)  # what all rules share says nothing about any of them
    means = means / np.maximum(np.linalg.norm(means, axis=1, keepdims=True), 1e-9)
    ids = list(groups)
    current = [group[0].applies_from is None for group in groups.values()]
    families = [family_of(group[0]) for group in groups.values()]
    closest = []
    for i, eid in enumerate(ids):
        order = np.argsort(-(means @ means[i]), kind="stable")
        fits = (
            int(j)
            for j in order
            if current[j]
            and families[j] != families[i]
            and section_of(ids[j]) != section_of(without_year(eid))
        )
        closest.append(list(islice(fits, RELATED)))
    return {"sources": dict(sources), "related": closest}


def build(
    chunks: Sequence[Chunk],
    vectors: Mapping[str, Sequence[float]],
    sources: Mapping[str, str],
    project=project,
) -> dict:
    groups = by_entry(chunks)
    positions = project(mean_vectors(groups, vectors))

    # a later rulebook words some headings differently, or prints a rule under "Changes for 2028"
    headings = {
        chapter_id(eid): chapter_of(group[0])
        for eid, group in groups.items()
        if group[0].applies_from is None
    }
    chapters: dict[tuple[str, str], int] = {}
    entries = []
    for (eid, group), xyz in zip(groups.items(), positions, strict=True):
        first = group[0]
        heading = headings.get(chapter_id(eid)) or chapter_of(first)
        chapter = chapters.setdefault((first.document, heading), len(chapters))
        lines = count_lines(join_parts([c.text for c in group]))
        entry = [eid, first.title or "", chapter, lines, *(round(float(v), 3) for v in xyz)]
        if first.past:  # its id doesn't say so: that names the season for later texts only
            entry.append(first.applies_until)
        entries.append(entry)
    return {"sources": dict(sources), "chapters": [list(c) for c in chapters], "entries": entries}


def write(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n")


def main() -> None:
    from pitwall import wall
    from pitwall.config import get_settings
    from pitwall.retrieval.vector import open_index

    settings = get_settings()
    lines = settings.chunks_path.read_text().splitlines()
    chunks = [Chunk.model_validate_json(line) for line in lines]
    # list items have vectors of their own; an entry's place comes from its whole text
    vectors = open_index(settings).vectors()
    first_vectors = {}
    for chunk in chunks:
        if chunk.chunk_id in vectors:
            first_vectors.setdefault(entry_id(chunk), vectors[chunk.chunk_id])
    for chunk in chunks:  # a restored rule isn't indexed twice: it sits where its twin does
        if chunk.same_as:
            vectors.setdefault(chunk.chunk_id, first_vectors[chunk.same_as])
    sources = source_hashes(settings.sources_path)
    atlas = build(chunks, vectors, sources)
    write(ATLAS_PATH, atlas)
    write(RELATED_PATH, related(chunks, vectors, sources))
    library = Library.load(settings.chunks_path, settings.sources_path, chunks)
    write(wall.WALL_PATH, wall.build(library, sources))
    total = sum(e[3] for e in atlas["entries"])
    write(SIZE_PATH, {"lines": total})
    print(f"{ATLAS_PATH}: {len(atlas['entries'])} entries, {total} lines")


if __name__ == "__main__":
    main()
