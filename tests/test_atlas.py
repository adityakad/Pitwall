import json
from pathlib import Path

import numpy as np

from fakes import make_chunk
from pitwall.atlas import RELATED, build, count_lines, normalise, related, source_hashes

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


def test_later_versions_are_in_the_chapter_of_the_current_rules():
    later = ["APPENDIX B5: APPROVED CHANGES", "Changes for 2028"]
    chunks = [
        make_chunk("B1.1.1", "now", heading_path=["ARTICLE B1: GENERAL"]),
        make_chunk("B1.1.1", "then", chunk_id="sporting:B1.1.1@2028", heading_path=later),
        make_chunk("C9.4.1", "new", chunk_id="technical:C9.4.1@2027", heading_path=["ARTICLE C9"]),
    ]
    for chunk in chunks[1:]:
        chunk.applies_from = 2027
    vectors = {c.chunk_id: [1.0, 0.0] for c in chunks}
    atlas = build(chunks, vectors, {}, lambda means: np.zeros((len(means), 3)))
    assert [atlas["chapters"][e[2]][1] for e in atlas["entries"]] == [
        *("ARTICLE B1: GENERAL", "ARTICLE B1: GENERAL"),
        "ARTICLE C9",
    ]


def test_a_text_that_has_ended_says_when_as_its_id_does_not():
    now = make_chunk("B1.1.1", "now", chunk_id="sporting:B1.1.1@2027")
    before = make_chunk("B1.1.1", "then", past=True, applies_from=2026, applies_until=2026)
    vectors = {c.chunk_id: [1.0, 0.0] for c in (now, before)}
    atlas = build([now, before], vectors, {}, lambda means: np.zeros((len(means), 3)))
    assert [e[7:] for e in atlas["entries"]] == [[], [2026]]


def test_committed_atlas_matches_the_pinned_documents():
    """The atlas is a build output: `make atlas` again after changing data/sources.json."""
    atlas = json.loads((ROOT / "web/public/atlas.json").read_text())
    assert atlas["sources"] == source_hashes(ROOT / "data/sources.json")
    ids = [e[0] for e in atlas["entries"]]
    assert len(ids) == len(set(ids)) > 1000
    assert {"sporting:B5.2.2", "sporting:B5.2.2@2027", "technical:C2.3.3"} <= set(ids)
    assert all(e[2] < len(atlas["chapters"]) for e in atlas["entries"])


def test_related_rules_come_from_elsewhere_and_are_in_force():
    chunks = [
        make_chunk("B1.1.1", "asked about"),
        make_chunk("B1.1.2", "same section"),
        make_chunk("B2.1.1", "close"),
        make_chunk("B2.1.1", "next year's", chunk_id="sporting:B2.1.1@2027", applies_from=2027),
        make_chunk("B3.1.1", "opposite"),
        make_chunk("B4.1.1", "less close"),
    ]
    points = [(1, 0), (1, 0.01), (1, 0.1), (1, 0.05), (-3, -1), (1, 0.8)]
    vectors = {c.chunk_id: p for c, p in zip(chunks, points, strict=True)}
    found = related(chunks, vectors, {"sporting": "abc"})
    assert found["sources"] == {"sporting": "abc"}
    assert found["related"][0] == [2, 5, 4]  # closest first
    assert found["related"][3] == [1, 0, 5, 4]  # not its own current version


def test_committed_related_rules_match_the_atlas():
    """Written with the atlas, and pointing into it."""
    atlas = json.loads((ROOT / "web/public/atlas.json").read_text())
    found = json.loads((ROOT / "web/data/related.json").read_text())
    assert found["sources"] == atlas["sources"]
    assert len(found["related"]) == len(atlas["entries"])
    for i, closest in enumerate(found["related"]):
        assert len(closest) == RELATED and i not in closest
        assert max(closest) < len(atlas["entries"])
