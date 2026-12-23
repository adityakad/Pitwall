"""The whole rulebook at a glance: every rule by section and chapter, and what becomes of it."""

import json
from pathlib import Path

import pytest

from fakes import make_chunk
from pitwall.atlas import source_hashes
from pitwall.config import Settings
from pitwall.ingest.changes import mark_changes
from pitwall.ingest.editions import Edition, Printed
from pitwall.library import Library
from pitwall.wall import WALL_PATH, build, chapter_key, label

ROOT = Path(__file__).resolve().parents[1]


def test_chapter_key():
    assert chapter_key("ARTICLE C3: AERODYNAMIC COMPONENTS") == "C3"
    assert chapter_key("APPENDIX C1: DEFINITIONS") == "Appendix C1"


def test_a_clause_is_named_by_its_own_words_if_the_title_is_its_sections():
    chunk = make_chunk("B8.2.1", "B8.2.1 The only Power Unit that may be used.", "Limits")
    [entry] = Library([chunk]).contents("sporting").chapters[0].sections[0].entries
    assert label(entry, "B8.2 Limits") == "The only Power Unit that may be used."
    assert label(entry, "B8.2 Something else") == "Limits"


def test_every_rule_is_there_once_with_what_becomes_of_it():
    path = ["ARTICLE B8: LIMITS", "B8.2 Units"]
    now = [
        make_chunk("B8.2.1", "B8.2.1 Stays.", heading_path=path),
        make_chunk("B8.2.2", "B8.2.2 Is reworded.", heading_path=path),
        make_chunk("B8.2.3", "B8.2.3 Goes.", heading_path=path),
        make_chunk("B8.2.4", "B8.2.4 Gets another number.", heading_path=path),
    ]
    then = [
        make_chunk("B8.2.2", "B8.2.2 Was reworded.", heading_path=path, applies_from=2027),
        make_chunk("B8.2.5", "B8.2.5 Is new.", heading_path=path, applies_from=2027),
    ]
    then[0] = then[0].model_copy(update={"chunk_id": "sporting:B8.2.2@2027"})
    then[1] = then[1].model_copy(update={"chunk_id": "sporting:B8.2.5@2027"})
    ids = ["sporting:B8.2.1", "sporting:B8.2.2@2027", "sporting:B8.2.4", "sporting:B8.2.5@2027"]
    edition = Edition(
        document="sporting",
        season=2027,
        title="2027 F1 Regulations - Section B [Sporting]",
        issue="Issue 01",
        entries=[Printed(entry_id=i, page=1) for i in ids],
    )
    library = Library(mark_changes([*now, *then]), editions=[edition])
    [section] = build(library, {})["sections"]
    assert (section["letter"], [b["season"] for b in section["books"]]) == ("B", [2026, 2027])
    [chapter] = section["chapters"]
    assert chapter["id"] == "B8"
    rules = {rule[1]: rule for rule in chapter["rules"]}
    assert list(rules) == ["Stays.", "Was reworded.", "Goes.", "Gets another number.", "Is new."]
    assert rules["Stays."] == ["sporting:B8.2.1", "Stays."]
    assert rules["Was reworded."][2:] == ["amended", "sporting:B8.2.2@2027"]
    assert rules["Is new."] == ["", "Is new.", "new", "sporting:B8.2.5@2027"]


def test_the_committed_file_matches_the_pinned_documents():
    wall = json.loads((ROOT / WALL_PATH).read_text())
    assert wall["sources"] == source_hashes(ROOT / "data/sources.json"), "run `make atlas`"
    assert [s["letter"] for s in wall["sections"]] == list("ABCDEF")


def test_the_committed_file_has_every_rule_and_change():
    settings = Settings(_env_file=None)
    if not (ROOT / settings.chunks_path).exists():
        pytest.skip("chunks.jsonl not built")
    library = Library.load(ROOT / settings.chunks_path, ROOT / settings.sources_path)
    sources = source_hashes(ROOT / "data/sources.json")
    assert build(library, sources) == json.loads((ROOT / WALL_PATH).read_text()), "run `make atlas`"
