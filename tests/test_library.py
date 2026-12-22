import json

import pytest

from fakes import make_chunk
from pitwall.library import Library, entry_id

CHUNKS = [
    make_chunk(
        "B1.6.2",
        "B1.6.2 First part of a long article.",
        "Pit Lane",
        chunk_id="sporting:B1.6.2#1",
        heading_path=["ARTICLE B1: ORGANISATION", "B1.6 Pit Lane"],
        page_start=10,
        page_end=10,
        part=1,
        total_parts=2,
    ),
    make_chunk(
        "B1.6.2",
        "Second part of the same article.",
        "Pit Lane",
        chunk_id="sporting:B1.6.2#2",
        heading_path=["ARTICLE B1: ORGANISATION", "B1.6 Pit Lane"],
        page_start=10,
        page_end=11,
        part=2,
        total_parts=2,
    ),
    make_chunk(
        "B5.2.2",
        "B5.2.2 The Pit Lane exit will be opened forty (40) minutes before the start.",
        "Reconnaissance Lap(s)",
        heading_path=["ARTICLE B5: TTCS", "B5.2 Reconnaissance Lap(s)"],
        page_start=35,
        page_end=35,
    ),
    make_chunk(
        "Appendix B1",
        "\N{LEFT DOUBLE QUOTATION MARK}Current Car\N{RIGHT DOUBLE QUOTATION MARK}: a car.",
        "Current Car",
        chunk_id="sporting:Appendix B1:current-car",
        heading_path=["APPENDIX B1: DEFINITIONS"],
        page_start=80,
        page_end=80,
    ),
    make_chunk(
        "Appendix B1",
        "\N{LEFT DOUBLE QUOTATION MARK}Demonstration Event\N{RIGHT DOUBLE QUOTATION MARK}: ...",
        "Demonstration Event",
        chunk_id="sporting:Appendix B1:demonstration-event",
        heading_path=["APPENDIX B1: DEFINITIONS"],
        page_start=80,
        page_end=80,
    ),
    make_chunk(
        "Appendix B2",
        "1. BRAKES",
        "PARC FERME WORKS",
        chunk_id="sporting:Appendix B2",
        page_start=85,
        page_end=85,
    ),
    make_chunk(
        "B5.2.2",
        "i. Each driver may complete a minimum of one (1) reconnaissance lap.",
        "Reconnaissance Lap(s)",
        chunk_id="sporting:B5.2.2@2027",
        heading_path=["APPENDIX B5: APPROVED CHANGES", "Changes for 2027", "ARTICLE B5: TTCS"],
        page_start=96,
        page_end=96,
        applies_from=2027,
    ),
]
URL = "https://www.fia.com/sporting.pdf"


@pytest.fixture
def library():
    return Library(CHUNKS, {"sporting": URL})


def test_entry_id_drops_the_part_suffix():
    assert entry_id(CHUNKS[1]) == "sporting:B1.6.2"
    assert entry_id(CHUNKS[-1]) == "sporting:B5.2.2@2027"


def test_entry_joins_parts_in_order_with_page_range_and_pdf_link(library):
    entry = library.entry("sporting:B1.6.2")
    assert entry.text == "B1.6.2 First part of a long article.\nSecond part of the same article."
    assert (entry.page, entry.page_end) == (10, 11)
    assert entry.pdf_url == f"{URL}#page=10"
    assert entry.heading_path == ["ARTICLE B1: ORGANISATION", "B1.6 Pit Lane"]


def test_entry_links_current_rule_and_future_change(library):
    current = library.entry("sporting:B5.2.2")
    assert [v.id for v in current.versions] == ["sporting:B5.2.2@2027"]
    assert current.versions[0].applies_from == 2027
    future = library.entry("sporting:B5.2.2@2027")
    assert [v.id for v in future.versions] == ["sporting:B5.2.2"]


def test_amended_definition_is_a_version_of_that_definition():
    now, later = (
        make_chunk("Appendix B1", text, "Current Car", chunk_id=f"sporting:Appendix B1{suffix}")
        for text, suffix in (("a car", ":current-car"), ("an F1 car", "@2027:current-car"))
    )
    other = make_chunk("Appendix B1", "x", "Fast Lane", chunk_id="sporting:Appendix B1:fast-lane")
    later.applies_from = 2027
    entry = Library([now, other, later]).entry("sporting:Appendix B1:current-car")
    assert [v.id for v in entry.versions] == ["sporting:Appendix B1@2027:current-car"]


def test_entry_says_what_changes_and_until_when():
    from pitwall.ingest.changes import mark_changes

    chunks = [
        make_chunk("B2.5.2", "The distance is 305km."),
        make_chunk("B2.5.2", "The distance is 290km.", chunk_id="sporting:B2.5.2@2027"),
        make_chunk("B2.5.2", "The distance is 305km.", chunk_id="sporting:B2.5.2@2028"),
    ]
    chunks[1].applies_from, chunks[2].applies_from = 2027, 2028
    mark_changes(chunks)
    library = Library(chunks)
    now = library.entry("sporting:B2.5.2")
    assert now.applies_until == 2026
    assert [(c.year, c.kind) for c in now.changes] == [(2027, "amended"), (2028, "restored")]
    assert library.entry("sporting:B2.5.2@2028").same_as == "sporting:B2.5.2"


def test_entry_with_a_split_table_shows_its_headings_once():
    head = "| Tyre | Sets |\n|---|---|"
    parts = [
        make_chunk(
            "B6.2.4", f"{head}\n| {row} |", chunk_id=f"sporting:B6.2.4#{n}", part=n, total_parts=2
        )
        for n, row in ((1, "Hard | 2"), (2, "Soft | 8"))
    ]
    entry = Library(parts).entry("sporting:B6.2.4")
    assert entry.text == f"{head}\n| Hard | 2 |\n| Soft | 8 |"
    assert entry.lead == "Tyre, Sets Hard, 2"


def test_definitions_are_separate_entries_not_versions(library):
    car = library.entry("sporting:Appendix B1:current-car")
    assert car.title == "Current Car"
    assert car.versions == []


def test_previous_and_next_follow_reading_order(library):
    entry = library.entry("sporting:B5.2.2")
    assert entry.previous.id == "sporting:B1.6.2"
    assert entry.next.id == "sporting:Appendix B1:current-car"
    assert library.entry("sporting:B1.6.2").previous is None
    assert library.entry("sporting:B5.2.2@2027").next is None


def test_unknown_entry_and_document(library):
    assert library.entry("sporting:Z9") is None
    assert library.contents("financial") is None


def test_documents(library):
    [doc] = library.documents()
    assert (doc.key, doc.issue, doc.entries, doc.pdf_url) == ("sporting", "Issue 09", 6, URL)


def test_contents_groups_by_chapter_and_section(library):
    toc = library.contents("sporting")
    headings = [c.heading for c in toc.chapters]
    assert headings == [
        "ARTICLE B1: ORGANISATION",
        "ARTICLE B5: TTCS",
        "APPENDIX B1: DEFINITIONS",
        "APPENDIX B2: PARC FERME WORKS",  # no heading path: built from id and title
        "APPENDIX B5: APPROVED CHANGES",
    ]
    b1 = toc.chapters[0]
    assert [s.heading for s in b1.sections] == ["B1.6 Pit Lane"]
    assert [e.id for e in b1.sections[0].entries] == ["sporting:B1.6.2"]
    definitions = toc.chapters[2].sections[0]
    assert definitions.heading is None
    assert [e.title for e in definitions.entries] == ["Current Car", "Demonstration Event"]
    assert toc.chapters[4].sections[0].heading == "Changes for 2027"


@pytest.mark.parametrize("query", ["B5.2.2", "b5.2.2", "Art. B5.2.2", "article b5.2.2", "B5.2.2."])
def test_find_article_by_id_current_rule_first(library, query):
    assert [e.id for e in library.find_article(query)] == [
        "sporting:B5.2.2",
        "sporting:B5.2.2@2027",
    ]


@pytest.mark.parametrize("query", ["pit lane", "B9.9.9", "Appendix B1", ""])
def test_find_article_ignores_non_ids(library, query):
    assert library.find_article(query) == []


def test_load_reads_chunks_and_source_urls(tmp_path):
    chunks = tmp_path / "chunks.jsonl"
    chunks.write_text("".join(c.model_dump_json() + "\n" for c in CHUNKS))
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"documents": [{"key": "sporting", "url": URL}]}))
    library = Library.load(chunks, sources)
    assert len(library) == 6
    assert library.documents()[0].pdf_url == URL
    assert Library.load(chunks, tmp_path / "missing.json").documents()[0].pdf_url is None


def test_find_article_heading_gives_its_clauses():
    chunks = [
        make_chunk("C3.10.1", "C3.10.1 a", chunk_id="technical:C3.10.1"),
        make_chunk("C3.10.2", "C3.10.2 b", chunk_id="technical:C3.10.2"),
        make_chunk("C3.100", "C3.100 not a child", chunk_id="technical:C3.100"),
    ]
    found = Library(chunks).find_article("Art. C3.10")
    assert [e.id for e in found] == ["technical:C3.10.1", "technical:C3.10.2"]


def test_lead_drops_the_article_id_and_repeated_title(library):
    toc = library.contents("sporting")
    b562 = next(
        e for c in toc.chapters for s in c.sections for e in s.entries if e.id == "sporting:B5.2.2"
    )
    assert b562.lead == "The Pit Lane exit will be opened forty (40) minutes before the start."
    long = make_chunk("B9.9.9", "B9.9.9 Heading Title\n" + "word " * 60, "Heading Title")
    text = Library([long]).entry("sporting:B9.9.9").lead
    assert text.startswith("word word") and text.endswith(" …") and len(text) <= 92
