"""The whole rulebook at a glance: every rule by section and chapter, and what becomes of it."""

import json
from collections import Counter
from pathlib import Path

import pytest

from fakes import make_chunk
from pitwall.atlas import source_hashes
from pitwall.config import Settings
from pitwall.ingest.editions import combine
from pitwall.ingest.models import Chunk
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


def _rulebook(season: int, *texts: str) -> list[Chunk]:
    path = ["ARTICLE B8: LIMITS", "B8.2 Units"]
    title = f"{season} F1 Regulations - Section B [Sporting]"
    chunks = [make_chunk(text.split()[0], text, heading_path=path) for text in texts]
    return [chunk.model_copy(update={"document_title": title}) for chunk in chunks]


def test_every_rule_is_there_once_with_what_becomes_of_it():
    stays = "Each driver may use no more than three engines in a season."
    goes = "Seals must be painted green by the team before the first race."
    moves = "Spare gearboxes are kept in a locked room next to the garage at every circuit."
    now = _rulebook(
        2026,
        f"B8.2.1 {stays}",
        "B8.2.2 A battery may be charged for thirty minutes on the grid.",
        f"B8.2.3 {goes}",
        f"B8.2.4 {moves}",
        "B8.2.5 tbc",
    )
    then = _rulebook(
        2027,
        f"B8.2.1 {stays}",
        "B8.2.2 A battery may be charged for forty minutes on the grid.",
        f"B8.2.3 {moves}",
        "B8.2.4 Fans that cool the brakes have to be switched off when the signal is given.",
    )
    chunks, editions = combine([now, then])
    [section] = build(Library(chunks, editions=editions), {})["sections"]
    assert (section["letter"], [b["season"] for b in section["books"]]) == ("B", [2026, 2027])
    [chapter] = section["chapters"]
    assert chapter["id"] == "B8"
    assert [[now, *fate] for now, _, *fate in chapter["rules"]] == [
        ["sporting:B8.2.1"],
        ["sporting:B8.2.2", "amended", "sporting:B8.2.2@2027"],
        ["sporting:B8.2.3", "removed"],
        ["sporting:B8.2.4", "moved", "sporting:B8.2.3@2027"],
        ["", "new", "sporting:B8.2.4@2027"],
    ]  # and not the "tbc", which says nothing


def test_the_committed_file_matches_the_pinned_documents():
    wall = json.loads((ROOT / WALL_PATH).read_text())
    assert wall["sources"] == source_hashes(ROOT / "data/sources.json"), "run `make atlas`"
    assert [s["letter"] for s in wall["sections"]] == list("ABCDEF")


def test_the_committed_file_has_every_rule_and_change():
    settings = Settings(_env_file=None)
    if not (ROOT / settings.chunks_path).exists():
        pytest.skip("chunks.jsonl not built")
    library = Library.load(ROOT / settings.chunks_path, ROOT / settings.sources_path)
    wall = json.loads((ROOT / WALL_PATH).read_text())
    assert build(library, source_hashes(ROOT / "data/sources.json")) == wall, "run `make atlas`"
    missing = []
    for section in wall["sections"]:
        rules = [rule for chapter in section["chapters"] for rule in chapter["rules"]]
        for at, book in enumerate(section["books"]):
            shown = [rule[3] if at and len(rule) > 3 else rule[0] for rule in rules]
            assert max(Counter(filter(None, shown)).values()) == 1
            contents = library.contents(section["key"], book["season"])
            entries = [e for c in contents.chapters for s in c.sections for e in s.entries]
            missing += [e.id for e in entries if e.id not in shown]
    # what the PDFs hold a place for, without saying anything
    assert missing == [
        "general:Appendix A1:reserve-drivers",
        "technical:Appendix C3",
        "operational:Appendix F2@2027",
    ]
