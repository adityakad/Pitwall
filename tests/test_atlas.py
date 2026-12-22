import json
from pathlib import Path

import numpy as np

from fakes import make_chunk
from pitwall.atlas import build, count_lines, normalise, source_hashes

ROOT = Path(__file__).parents[1]


def test_build_groups_parts_and_counts_lines():
    chunks = [
        make_chunk("B1.1.1", "B1.1.1 One\ntwo\n\nthree", "Intro"),
        make_chunk("B1.1.2", "part one\nof a long article", "Long"),
        make_chunk("B1.1.2", "part two", "Long"),
    ]
    chunks[1].chunk_id, chunks[2].chunk_id = "sporting:B1.1.2#1", "sporting:B1.1.2#2"
    vectors = {c.chunk_id: [float(i), 1.0] for i, c in enumerate(chunks)}
    seen = {}

    def project(means: np.ndarray) -> np.ndarray:
        seen["means"] = means
        return np.zeros((len(means), 3))

    atlas = build(chunks, vectors, {"sporting": "abc"}, project)
    assert [e[0] for e in atlas["entries"]] == ["sporting:B1.1.1", "sporting:B1.1.2"]
    assert [e[3] for e in atlas["entries"]] == [3, 3]  # one point per non-empty line
    assert seen["means"].tolist() == [[0.0, 1.0], [1.5, 1.0]]  # parts of an article are averaged
    assert atlas["sources"] == {"sporting": "abc"}


def test_normalise_centres_and_scales():
    points = np.random.default_rng(1).normal(5.0, 3.0, (500, 3))
    radii = np.linalg.norm(normalise(points), axis=1)
    assert np.mean(radii <= 1.0) > 0.97
    assert count_lines(" a \n\n  \nb") == 2


def test_table_rows_are_lines_and_their_headings_count_once():
    head = "| Tyre | Sets |\n|---|---|"
    chunks = [
        make_chunk("B6.2.4", f"{head}\n| Hard | 2 |", chunk_id="sporting:B6.2.4#1"),
        make_chunk("B6.2.4", f"{head}\n| Soft | 8 |", chunk_id="sporting:B6.2.4#2"),
    ]
    vectors = {c.chunk_id: [1.0, 0.0] for c in chunks}
    atlas = build(chunks, vectors, {}, lambda means: np.zeros((len(means), 3)))
    assert atlas["entries"][0][3] == 3  # the headings and two rows


def test_committed_atlas_matches_the_pinned_documents():
    """The atlas is a build output: `make atlas` again after changing data/sources.json."""
    atlas = json.loads((ROOT / "web/public/atlas.json").read_text())
    assert atlas["sources"] == source_hashes(ROOT / "data/sources.json")
    ids = [e[0] for e in atlas["entries"]]
    assert len(ids) == len(set(ids)) > 1000
    assert {"sporting:B5.2.2", "sporting:B5.2.2@2027", "technical:C2.3.3"} <= set(ids)
    assert all(len(e) == 7 and e[2] < len(atlas["chapters"]) for e in atlas["entries"])
