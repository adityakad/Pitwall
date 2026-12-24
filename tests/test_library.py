import json

import pytest

from fakes import make_chunk
from pitwall.ingest.editions import add_edition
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
    return Library(CHUNKS, {("sporting", 2026): URL})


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
    later = library.entry("sporting:B2.5.2@2027")
    assert now.seasons == later.seasons  # every version tells the whole story
    assert [(s.year, s.until, s.kind, s.entry_id) for s in now.seasons] == [
        (2026, 2026, "current", "sporting:B2.5.2"),
        (2027, 2027, "amended", "sporting:B2.5.2@2027"),
        (2028, None, "restored", "sporting:B2.5.2"),
    ]
    [edit] = now.seasons[1].edits
    assert (edit.at, edit.added, edit.removed) == (len("Thedistanceis"), len("290km"), "305km")
    assert [e.removed for e in now.seasons[2].edits] == ["290km"]
    assert now.seasons[0].edits == []

    changes = library.changes()
    assert [(c.season.year, c.entry.id) for c in changes] == [
        (2027, "sporting:B2.5.2@2027"),
        (2028, "sporting:B2.5.2"),
    ]
    shown = [[(w.text, w.change) for w in excerpt] for c in changes for excerpt in c.excerpts]
    assert shown[0][1:3] == [("305km", "removed"), ("290km", "added")]
    assert shown[1][1:3] == [("290km", "removed"), ("305km", "added")]
    assert [c.season.edits for c in changes] == [[], []]  # the article's own page has them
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
    assert (doc.key, doc.issue, doc.entries, doc.pdf_url) == ("sporting", "Issue 09", 5, URL)
    assert (doc.season, doc.later) == (2026, [])


def test_contents_groups_by_chapter_and_section(library):
    toc = library.contents("sporting")
    headings = [c.heading for c in toc.chapters]
    assert headings == [
        "ARTICLE B1: ORGANISATION",
        "ARTICLE B5: TTCS",
        "APPENDIX B1: DEFINITIONS",
        "APPENDIX B2: PARC FERME WORKS",  # no heading path: built from id and title
    ]  # an approved change isn't listed: it is a version of an article that is
    b1 = toc.chapters[0]
    assert [s.heading for s in b1.sections] == ["B1.6 Pit Lane"]
    assert [e.id for e in b1.sections[0].entries] == ["sporting:B1.6.2"]
    definitions = toc.chapters[2].sections[0]
    assert definitions.heading is None
    assert [e.title for e in definitions.entries] == ["Current Car", "Demonstration Event"]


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
    document = {"key": "sporting", "season": 2026, "url": URL}
    sources.write_text(json.dumps({"documents": [document]}))
    library = Library.load(chunks, sources)
    assert len(library) == 6
    assert library.documents()[0].pdf_url == URL
    assert Library.load(chunks, tmp_path / "missing.json").documents()[0].pdf_url is None


def test_find_article_in_every_section():
    chunk = make_chunk("D4.1.2", "D4.1.2 The Cost Cap", chunk_id="financial:D4.1.2")
    assert [e.id for e in Library([chunk]).find_article("art. d4.1.2")] == ["financial:D4.1.2"]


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


def test_entry_without_changes_has_one_season(library):
    [season] = library.entry("sporting:B1.6.2").seasons
    assert (season.year, season.until, season.kind) == (2026, None, "current")
    assert library.changes() == []


def test_changes_are_in_reading_order_under_their_chapter():
    from pitwall.ingest.changes import mark_changes

    future = ["APPENDIX B5: APPROVED CHANGES", "Changes for 2027"]
    chunks = [
        make_chunk("B5.2.1", "one", heading_path=["ARTICLE B5: TTCS"]),
        make_chunk("B5.14.1", "two", heading_path=["ARTICLE B5: TTCS"]),
        *(
            make_chunk(
                article,
                "changed",
                chunk_id=f"sporting:{article}@2027",
                heading_path=[*future, "ARTICLE B5: TTCS"],
                applies_from=2027,
            )
            for article in ("B5.14.1", "B5.2.1", "B5.9.9")
        ),
    ]
    found = Library(mark_changes(chunks)).changes()
    assert [(c.entry.article_id, c.season.kind) for c in found] == [
        ("B5.2.1", "amended"),
        ("B5.9.9", "new"),
        ("B5.14.1", "amended"),
    ]
    assert {c.chapter for c in found} == {"ARTICLE B5: TTCS"}


def test_references_open_the_version_of_the_same_season():
    from pitwall.ingest.changes import mark_changes

    chunks = [
        make_chunk("B5.1.1", "See Article B5.2, Article B5.1.1 and Article A7.5.1."),
        make_chunk("B5.1.1", "See Article B5.2 only.", chunk_id="sporting:B5.1.1@2027"),
        make_chunk("B5.2.1", "Old."),
        make_chunk("B5.2.1", "New.", chunk_id="sporting:B5.2.1@2027"),
    ]
    chunks[1].applies_from = chunks[3].applies_from = 2027
    library = Library(mark_changes(chunks))
    # B5.2 is a heading: its first clause opens. No link to itself, or to section A.
    assert library.entry("sporting:B5.1.1").references == {"B5.2": "sporting:B5.2.1"}
    assert library.entry("sporting:B5.1.1@2027").references == {"B5.2": "sporting:B5.2.1@2027"}


def test_entry_explains_the_terms_it_uses():
    chunks = [
        make_chunk("B1.1.1", "A Current Car may be used."),
        *(c for c in CHUNKS if c.chunk_id.endswith("current-car")),
    ]
    [term] = Library(chunks).entry("sporting:B1.1.1").terms
    assert (term.entry_id, term.forms) == ("sporting:Appendix B1:current-car", ["Current Car"])


def test_parts_of_an_article(library):
    assert CHUNKS[1] in library.parts("sporting:B1.6.2")
    assert library.parts("sporting:Z9") == []


# --- next season's rulebook -----------------------------------------------------------

NEXT = "2027 F1 Regulations - Section B [Sporting]"
NEXT_URL = "https://www.fia.com/sporting-2027.pdf"


@pytest.fixture
def two_seasons():
    """Art. B8.2.2 goes, so B8.2.3 (reworded) becomes B8.2.2 in 2027. B8.2.1 stays."""
    path = ["ARTICLE B8: POWER UNIT USAGE", "B8.2 Limits"]
    now = [
        make_chunk("B8.2.1", "B8.2.1 The seals are described in Article B8.2.3.", page_start=50),
        make_chunk(
            "B8.2.2", "B8.2.2 A Power Unit element may be moved between cars.", page_start=51
        ),
        make_chunk("B8.2.3", "B8.2.3 The FIA attaches four seals to every element.", page_start=52),
    ]
    then = [
        make_chunk("B8.2.1", "B8.2.1 The seals are described in Article B8.2.3.", page_start=60),
        make_chunk("B8.2.2", "B8.2.2 The FIA attaches five seals to every element.", page_start=61),
    ]
    for chunk in now + then:
        chunk.heading_path = path
    for chunk in then:
        chunk.document_title, chunk.issue = NEXT, "Issue 02"
    chunks, edition = add_edition(now, then)
    urls = {("sporting", 2026): URL, ("sporting", 2027): NEXT_URL}
    return Library(chunks, urls, [edition])


def test_each_season_has_its_own_contents(two_seasons):
    def listed(season):
        toc = two_seasons.contents("sporting", season)
        return toc.season, [e.id for c in toc.chapters for s in c.sections for e in s.entries]

    now = (2026, ["sporting:B8.2.1", "sporting:B8.2.2", "sporting:B8.2.3"])
    assert listed(None) == listed(2026) == now
    assert listed(2027) == (2027, ["sporting:B8.2.1", "sporting:B8.2.2@2027"])
    assert two_seasons.contents("sporting", 2030) is None
    [document] = two_seasons.documents()
    [later] = document.later
    assert (document.entries, document.pdf_url) == (3, URL)
    assert (later.season, later.issue, later.entries, later.pdf_url) == (
        *(2027, "Issue 02", 2),
        NEXT_URL,
    )


def test_a_repeated_rule_says_where_the_later_rulebook_has_it(two_seasons):
    entry = two_seasons.entry("sporting:B8.2.1")
    assert (entry.repeated.season, entry.repeated.issue, entry.repeated.page) == (
        *(2027, "Issue 02"),
        60,
    )
    assert entry.pdf_url == f"{URL}#page=50"
    assert entry.repeated.pdf_url == f"{NEXT_URL}#page=60"
    assert two_seasons.entry("sporting:B8.2.3").repeated is None


def test_versions_follow_the_rule_not_its_number(two_seasons):
    entry = two_seasons.entry("sporting:B8.2.3")
    assert [v.id for v in entry.versions] == ["sporting:B8.2.2@2027"]
    assert [(s.year, s.kind, s.article_id) for s in entry.seasons] == [
        (2026, "current", "B8.2.3"),
        (2027, "amended", "B8.2.2"),
    ]
    later = two_seasons.entry("sporting:B8.2.2@2027")
    assert later.pdf_url == f"{NEXT_URL}#page=61"
    assert later.previous.id == "sporting:B8.2.1" and later.next is None  # 2027's own order


def test_an_article_number_means_the_rule_that_has_it_that_season(two_seasons):
    """2026's B8.2.1 says "Article B8.2.3". 2027's rulebook has no such article."""
    assert two_seasons.entry("sporting:B8.2.1").references == {"B8.2.3": "sporting:B8.2.3"}
    assert two_seasons._article("B8.2.2", 2026) == "sporting:B8.2.2"
    assert two_seasons._article("B8.2.2", 2027) == "sporting:B8.2.2@2027"
    assert two_seasons._article("B8.2.3", 2027) is None


def test_rules_by_number_for_a_season(two_seasons):
    assert two_seasons.rules("B8.2.2", 2026) == ["sporting:B8.2.2"]
    assert two_seasons.rules("b8.2.2", 2027) == ["sporting:B8.2.2@2027"]
    assert two_seasons.rules("B8.2.3", 2027) == []
    assert two_seasons.rules("B8", 2028) == ["sporting:B8.2.1", "sporting:B8.2.2@2027"]
    assert two_seasons.rules("B8.2.20", 2026) == []


def test_changes_list_removed_and_renumbered_rules(two_seasons):
    found = {c.entry.id: c for c in two_seasons.changes()}
    gone = found["sporting:B8.2.2"]
    assert (gone.season.kind, gone.season.year, gone.before) == ("removed", 2027, None)
    seals = found["sporting:B8.2.2@2027"]
    assert (seals.season.kind, seals.before, seals.entry.article_id) == (
        *("amended", "B8.2.3"),
        "B8.2.2",
    )
    assert seals.chapter == gone.chapter == "ARTICLE B8: POWER UNIT USAGE"
