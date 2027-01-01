import pytest

from pitwall.ingest.chunker import (
    body_start,
    chunk_pages,
    join_parts,
    looks_like_article_start,
    plausible_next,
    spell_out_tables,
    strip_page_header,
    without_table_marks,
)
from pitwall.ingest.models import DocumentInfo, Page

DOC = DocumentInfo(
    key="sporting",
    section="B",
    title="2026 F1 Regulations - Section B [Sporting]",
    issue="Issue 09",
    filename="b.pdf",
)

# Header band exactly as pypdf extracts it from the Sporting PDF.
B_HEADER = """SECTION B: SPORTING REGULATIONS

0

B

B{n}
2026 Formula 1 Regulations - Section B [Sporting]
©2026 Fédération Internationale de l\N{RIGHT SINGLE QUOTATION MARK}Automobile
01 October 2026
Issue 09
"""

TOC = """CONTENTS:
ARTICLE B1: ORGANISATION OF A COMPETITION 4
B1.1 General Principles & Provisions 4
B1.7 Changes Of Driver 11
APPENDIX B1: DEFINITIONS 85
"""


def page(n: int, body: str) -> Page:
    return Page(number=n, text=B_HEADER.format(n=n) + body)


def chunks_of(*bodies: str, max_chars: int = 2000):
    pages = [page(i + 1, b) for i, b in enumerate(bodies)]
    return chunk_pages(pages, DOC, max_chars=max_chars)


def by_id(chunks):
    return {c.chunk_id: c for c in chunks}


# --- page header -------------------------------------------------------------


def test_strips_sporting_header_band():
    assert strip_page_header(B_HEADER.format(n=11) + "B1.6.4 Closing of the Pit Lane\n") == [
        "B1.6.4 Closing of the Pit Lane"
    ]


def test_strips_technical_single_line_header():
    text = (
        "SECTION C: TECHNICAL REGULATIONS\n \n  \nC11 2026 Formula 1 Regulations - Section C "
        "[Technical] ©2026 Fédération Internationale de l\N{RIGHT SINGLE QUOTATION MARK}Automobile "
        "19 October 2026 Issue 21 \n"
        "0 \n \nC \nd. RV-FLOOR-SIDEWALL. \n"
    )
    assert strip_page_header(text) == ["d. RV-FLOOR-SIDEWALL."]


def test_header_patterns_only_apply_at_top_of_page():
    lines = strip_page_header(B_HEADER.format(n=3) + "Some text\nIssue 09\n")
    assert lines == ["Some text", "Issue 09"]


def test_drops_governance_and_elision_lines():
    body = "Advisory Committee: TAC\nGovernance: F1 Commission / WMSC\n…/…\n../..\nReal text\n"
    assert strip_page_header(body) == ["Real text"]


# --- structure -----------------------------------------------------------------


def test_contents_pages_are_skipped():
    chunks = chunks_of(
        TOC,
        "ARTICLE B1: ORGANISATION OF A COMPETITION\nB1.1 General Principles & Provisions\n"
        "B1.1.1 A Competition commences four (4) hours before FP1.\n",
    )
    assert [c.article_id for c in chunks] == ["B1.1.1"]
    assert chunks[0].page_start == 2


def test_body_start_ignores_toc_headings():
    lines = [(1, "ARTICLE B1: ORGANISATION OF A COMPETITION 4"), (2, "ARTICLE B1: ORGANISATION")]
    assert body_start(lines) == 1


def test_clauses_inherit_heading_and_path():
    chunks = by_id(
        chunks_of(
            "ARTICLE B1: ORGANISATION OF A COMPETITION\n"
            "B1.7 Changes Of Driver\n"
            "B1.7.1 During a Championship each Competitor will be permitted to use a maximum of\n"
            "four (4) drivers in Races.\n"
            "B1.7.2 Provided any change receives the consent of the stewards:\n"
            "a. At each Competition, at any time.\n"
        )
    )
    assert set(chunks) == {"sporting:B1.7.1", "sporting:B1.7.2"}
    c = chunks["sporting:B1.7.1"]
    assert c.title == "Changes Of Driver"
    assert c.heading_path == ["ARTICLE B1: ORGANISATION OF A COMPETITION", "B1.7 Changes Of Driver"]
    assert c.text.endswith("four (4) drivers in Races.")
    assert chunks["sporting:B1.7.2"].text.endswith("a. At each Competition, at any time.")


def test_heading_with_own_text_is_a_chunk_and_heading_only_is_not():
    chunks = by_id(
        chunks_of(
            "ARTICLE B1: ORGANISATION OF A COMPETITION\n"
            "B1.6 Pit Lane\n"
            "B1.6.1 Closing of the Pit Lane\n"
            "In exceptional circumstances the Race Director may close the pit entry.\n"
        )
    )
    assert list(chunks) == ["sporting:B1.6.1"]
    assert chunks["sporting:B1.6.1"].title == "Closing of the Pit Lane"


def test_chunk_spans_page_break():
    chunks = chunks_of(
        "ARTICLE B1: ORGANISATION\nB1.1 General\nB1.1.1 First part of the clause\n",
        "continues on the next page.\nB1.1.2 Next clause.\n",
    )
    first = by_id(chunks)["sporting:B1.1.1"]
    assert (first.page_start, first.page_end) == (1, 2)
    assert by_id(chunks)["sporting:B1.1.2"].page_start == 2


def test_wrapped_cross_reference_stays_in_body():
    chunks = by_id(
        chunks_of(
            "ARTICLE B5: TOTAL TIME CLASSIFIED SESSIONS\nB5.7 Start Procedure\n"
            "B5.7.1 If a problem arises the procedure in Article\n"
            "B5.9 will be followed.\n"
            "B5.7.2 When the F1 Cars return to the grid they must stop.\n"
        )
    )
    assert set(chunks) == {"sporting:B5.7.1", "sporting:B5.7.2"}
    assert "B5.9 will be followed." in chunks["sporting:B5.7.1"].text


def test_summary_table_rows_are_not_articles():
    chunks = by_id(
        chunks_of(
            "ARTICLE B3: TESTS\nB3.4 Load Tests\nB3.4.1 Conditions for all tests.\n"
            "B3.4.2 Fuel Tank Side No Yes Yes Yes No\n"
            "B3.4.3 Wheel Contact No Yes Yes Yes No\n"
            "B3.4.2 Fuel tank side test\nThe test is carried out as follows.\n"
        )
    )
    assert set(chunks) == {"sporting:B3.4.1", "sporting:B3.4.2"}
    assert chunks["sporting:B3.4.2"].title == "Fuel tank side test"


def test_repeated_heading_number_keeps_both():
    chunks = chunks_of(
        "ARTICLE B1: ORGANISATION\nB1.5 General Safety\n"
        "B1.5.1 Rain Hazard\nRain text.\nB1.5.1 Normal & Low Grip Condition(s)\nGrip text.\n"
    )
    assert [c.chunk_id for c in chunks] == ["sporting:B1.5.1", "sporting:B1.5.1~2"]
    assert [c.title for c in chunks] == ["Rain Hazard", "Normal & Low Grip Condition(s)"]


def test_long_article_is_split_into_parts():
    clause = "\n".join(f"{chr(97 + i)}. " + "word " * 15 for i in range(10))
    chunks = chunks_of(f"ARTICLE B1: ORG\nB1.1 General\nB1.1.1 Intro:\n{clause}\n", max_chars=300)
    assert len(chunks) > 1
    assert {c.article_id for c in chunks} == {"B1.1.1"}
    assert [c.chunk_id for c in chunks][:2] == ["sporting:B1.1.1#1", "sporting:B1.1.1#2"]
    assert all(c.total_parts == len(chunks) for c in chunks)
    assert all(len(c.text) <= 300 for c in chunks)


def test_a_new_topic_in_a_long_appendix_starts_a_part_of_its_own():
    """At the end of twenty lines about something else, the price of an engine wasn't found."""
    about = "\n".join(
        "The PU Manufacturer supplies its customers. " + "word " * 5 for _ in range(6)
    )
    text = (
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 Intro.\n"
        f"APPENDIX B1: SUPPLY\n1.1 Obligations\n1.2 Annulment of the supply\n{about}\n"
        "1.3 Annulment must be notified.\n"
        "1.4 Maximum supply price\nThe price is 17 million Euros.\n"
    )
    parts = [c.text for c in chunks_of(text, max_chars=500) if c.article_id == "Appendix B1"]
    assert parts[-1] == "1.4 Maximum supply price\nThe price is 17 million Euros."
    assert parts[0].startswith("1.1 Obligations\n1.2 Annulment")  # too little before it to cut
    assert "1.3 Annulment must be notified." in parts[0]  # a rule, not a heading


# --- appendices ----------------------------------------------------------------


def test_definitions_are_one_chunk_per_term():
    chunks = by_id(
        chunks_of(
            "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 Text.\n"
            "APPENDIX B1: DEFINITIONS\nPART A: GENERAL\n"
            "“Fast Lane”: The Pit Lane will be divided into two lanes, the lane closest\n"
            "to the pit wall will be designated the Fast Lane.\n"
            "“Historic Car” (or “HC”) is defined as an older car.\n"
        )
    )
    fast = chunks["sporting:Appendix B1:fast-lane"]
    assert fast.article_id == "Appendix B1"
    assert fast.title == "Fast Lane"
    assert fast.heading_path == ["APPENDIX B1: DEFINITIONS", "PART A: GENERAL"]
    assert fast.text.endswith("designated the Fast Lane.")
    assert "sporting:Appendix B1:historic-car" in chunks


def test_a_long_appendix_title_runs_on_to_the_next_line():
    chunks = chunks_of(
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 Text.\n"
        "APPENDIX B2: HOMOLOGATION OF POWER UNITS, FUEL AND OIL FOR\n2026-2030\n1 The dossier.\n"
    )
    assert chunks[-1].title == "HOMOLOGATION OF POWER UNITS, FUEL AND OIL FOR 2026-2030"
    assert "2026-2030" not in chunks[-1].text.replace(chunks[-1].title, "")


def test_future_changes_get_applies_from_and_distinct_ids():
    chunks = by_id(
        chunks_of(
            "ARTICLE B2: FORMAT\nB2.5 Race Session\nB2.5.2 Race distance is 305km.\n"
            "APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS\n"
            "Changes for 2027\nARTICLE B2: FORMAT\n…/…\nB2.5 Race Session\n../..\n"
            "B2.5.2 Race Session Distance\nThe distance of the Race shall be 290km.\n"
            "Changes for 2028\nARTICLE B2: FORMAT\nB2.5.2 Race distance is 280km.\n"
            "APPENDIX B1: DEFINITIONS\n“Current Car” is defined as a 2028 car.\n"
        )
    )
    assert chunks["sporting:B2.5.2"].applies_from is None
    future = chunks["sporting:B2.5.2@2027"]
    assert future.article_id == "B2.5.2"
    assert future.applies_from == 2027
    assert future.heading_path[:2] == [
        "APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS",
        "Changes for 2027",
    ]
    assert chunks["sporting:B2.5.2@2028"].applies_from == 2028
    assert chunks["sporting:Appendix B1@2028:current-car"].applies_from == 2028


def test_the_2027_wording_of_the_approved_changes_and_its_introduction():
    chunks = by_id(
        chunks_of(
            "ARTICLE B2: FORMAT\nB2.5 Race Session\nB2.5.2 Race distance is 290km.\n"
            "APPENDIX B5: APPROVED CHANGES FOR FUTURE YEARS\n"
            "The text below was approved. It is given for information only.\n"
            "Changes Approved for 2028\nARTICLE B2: FORMAT\nB2.5.2 Race distance is 305km.\n"
        )
    )
    assert list(chunks) == ["sporting:B2.5.2", "sporting:B2.5.2@2028"]
    assert chunks["sporting:B2.5.2@2028"].applies_from == 2028


def test_the_other_wording_of_the_approved_changes():
    """Section A: "Approved Changes for Section A from 1 January 2029 onwards"."""
    chunks = chunks_of(
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 First rule applies.\n"
        "APPENDIX B2: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS\n"
        "Approved Changes for Section B from 1 January 2029 onwards\n"
        "B1.1.1 Another rule applies.\n"
    )
    assert [(c.chunk_id, c.applies_from) for c in chunks] == [
        ("sporting:B1.1.1", None),
        ("sporting:B1.1.1@2029", 2029),
    ]


def test_a_definition_printed_twice_is_kept_once():
    twice = "“Race” means the race.\n“Sprint” means the sprint.\n“Race” means the race.\n"
    chunks = chunks_of("ARTICLE B1: ORG\nB1.1 A\nB1.1.1 Rule.\nAPPENDIX B1: DEFINITIONS\n" + twice)
    assert [c.title for c in chunks if c.article_id == "Appendix B1"] == ["Race", "Sprint"]


def test_year_without_changes_adds_nothing_to_the_article_before_it():
    chunks = chunks_of(
        "ARTICLE B2: FORMAT\nB2.5 Race\nB2.5.2 Race distance is 305km.\n"
        "APPENDIX B5: APPROVED CHANGES TO SECTION B FOR SUBSEQUENT YEARS\n"
        "Changes for 2028\nARTICLE B2: FORMAT\nB2.5.2 Race distance is 280km.\n"
        "Changes for 2029\n• None\n"
    )
    assert by_id(chunks)["sporting:B2.5.2@2028"].text == "B2.5.2 Race distance is 280km."


# --- tables ----------------------------------------------------------------------------

TABLE = """| Tyre | Normal | Sprint |
|---|---|---|
| Hard | 2 | 2 |
| Soft | 8 | 6 |"""
TYRES = "ARTICLE B6: TYRES\nB6.2 Allocation\nB6.2.1 Sets for each driver:\n"


def test_table_stays_with_its_article_and_repeated_headings_are_dropped():
    more = "| Tyre | Normal | Sprint |\n|---|---|---|\n| Inters | 5 | 6 |\nB6.2.2 Next.\n"
    chunks = by_id(chunks_of(f"{TYRES}{TABLE}\n", more))
    assert set(chunks) == {"sporting:B6.2.1", "sporting:B6.2.2"}
    text = chunks["sporting:B6.2.1"].text
    assert text.endswith(f"{TABLE}\n| Inters | 5 | 6 |")


def test_article_ids_inside_a_table_do_not_start_articles():
    rows = "| Test | Article |\n|---|---|\n| Roll hoop | B6.2.2 |\n| B6.3.1 | see there |\n"
    ids = {c.article_id for c in chunks_of(f"{TYRES}{rows}")}
    assert "B6.2.2" not in ids


def test_long_table_repeats_its_headings_in_every_part_and_joins_back():
    rows = "\n".join(f"| Item {i} | {'word ' * 8}| yes |" for i in range(12))
    table = f"| Name | Description | Allowed |\n|---|---|---|\n{rows}"
    chunks = chunks_of(f"{TYRES}{table}\n", max_chars=400)
    assert len(chunks) > 1
    assert all("| Name | Description | Allowed |\n|---|---|---|" in c.text for c in chunks)
    whole = join_parts([c.text for c in chunks])
    assert whole.count("| Name |") == 1 and whole.count("| Item ") == 12


def test_spell_out_tables_puts_names_beside_values():
    assert spell_out_tables(f"Sets:\n{TABLE}\nEnd.").split("\n") == [
        "Sets:",
        "| Tyre: Hard | Normal: 2 | Sprint: 2 |",
        "| Tyre: Soft | Normal: 8 | Sprint: 6 |",
        "End.",
    ]


def test_previews_show_tables_without_marks():
    assert without_table_marks(TABLE) == "Tyre, Normal, Sprint\nHard, 2, 2\nSoft, 8, 6"


def test_gaps_left_by_struck_out_words_are_closed():
    [chunk] = chunks_of(
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 During any LTCS , as in Article B1. 2.3 .\n"
    )
    assert chunk.text == "B1.1.1 During any LTCS, as in Article B1.2.3."


@pytest.mark.parametrize(
    ("printed", "read"),
    [
        ("Articles C5.13. 7 and C5. 17.7 apply", "Articles C5.13.7 and C5.17.7 apply"),
        ("C3.1.1 C u r v a t u r e of the surface", "C3.1.1 Curvature of the surface"),
        ("any LTCS , (or TTCS ) and", "any LTCS, (or TTCS) and"),
        ("a “ Rain Hazard” may be", "a “Rain Hazard” may be"),
        ("A 5 m gap, B 6 m", "A 5 m gap, B 6 m"),  # single letters that aren't one word
        ("in Article 1 of Appendix A 6 to supply", "in Article 1 of Appendix A6 to supply"),
        ("the fundamental value s of the FIA", "the fundamental values of the FIA"),
        ("Name: ............................ Date:", "Name: … Date:"),  # a form's blanks
    ],
)
def test_gaps_in_words_and_numbers_are_closed(printed, read):
    assert strip_page_header(printed) == [read]


def test_notes_on_where_a_rule_went_are_not_rules():
    chunks = chunks_of(
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 First rule applies.\n[Moved to Article B1.1.4]\n"
        "B1.1.2 Second rule applies.\nRemoved from 2027 regs\n/…/\n[now covered by B1.1.5]\n"
        "[Advisory Committee: Sporting]\nB1.1.3 [Replaced by Article B1.1.4]\n"
        "[driver definitions to be reviewed]\n"
        "[Article B4 will be entirely replaced with the text below]\n"
    )
    assert [c.text for c in chunks] == [
        "B1.1.1 First rule applies.",
        "B1.1.2 Second rule applies.",
    ]


def test_a_full_stop_left_alone_ends_the_line_before():
    """What stood between them was struck out."""
    [chunk] = chunks_of(
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 At most five may be used\n.\nThis includes both.\n"
    )
    assert chunk.text == "B1.1.1 At most five may be used.\nThis includes both."


def test_a_short_rule_is_not_taken_for_a_heading():
    """Art. C5.2.4 (fuel flow below 10,500 rpm) was lost like this until December 2026."""
    chunks = by_id(
        chunks_of(
            "ARTICLE B5: PU\nB5.2 Fuel Flow\nB5.2.3 Fuel mass flow must not exceed 100kg/h.\n"
            "B5.2.4 The fuel flow must not exceed this:\nEF = 0.27*N + 165\n"
            "B5.2.5 Another rule applies here.\n"
        )
    )
    assert chunks["sporting:B5.2.4"].text == (
        "B5.2.4 The fuel flow must not exceed this:\nEF = 0.27*N + 165"
    )


def test_the_first_line_of_a_sentence_is_not_its_title():
    [chunk] = chunks_of(
        "ARTICLE B2: ORG\nB2.4 Numbers\nB2.4.1 A driver forfeits their number if they confirm\n"
        "that they wish to in writing.\n"
    )
    assert chunk.title == "Numbers"


def test_a_quoted_word_at_the_start_of_a_line_does_not_end_a_definition():
    chunks = by_id(
        chunks_of(
            "APPENDIX B1: DEFINITIONS\n“PU component”: any of the parts marked as\n"
            "“PU-CE” in the table, with their mountings.\n“Plenum”: the volume before the inlets.\n"
        )
    )
    assert list(chunks) == [
        "sporting:Appendix B1:pu-component",
        "sporting:Appendix B1:plenum",
    ]
    assert "with their mountings" in chunks["sporting:Appendix B1:pu-component"].text


def test_other_appendix_is_one_chunk_by_size():
    chunks = chunks_of(
        "ARTICLE B1: ORG\nB1.1 General\nB1.1.1 Text.\n"
        "APPENDIX B4: PODIUM CEREMONY\nThe ceremony runs as follows.\nB1.1.1 is cited here.\n"
    )
    podium = by_id(chunks)["sporting:Appendix B4"]
    assert podium.title == "PODIUM CEREMONY"
    assert "B1.1.1 is cited here." in podium.text


def test_chunk_ids_are_unique_and_citation_is_readable():
    chunks = chunks_of(
        "ARTICLE B1: ORGANISATION\nB1.7 Changes Of Driver\nB1.7.1 Drivers may be added.\n"
    )
    assert chunks[0].citation() == (
        "2026 F1 Regulations - Section B [Sporting], Art. B1.7.1 (Changes Of Driver), p.1"
    )


# --- helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("prev", "new", "expected"),
    [
        ((1,), (1, 1), True),  # first sub-article
        ((1,), (1, 7), True),  # any sub-article right after an ARTICLE heading
        ((1,), (2, 3), False),  # but not one of another article
        ((1, 7), (1, 7, 1), True),  # first clause
        ((12, 1), (12, 1, 2), True),  # first clause numbered 2 (unnumbered .1)
        ((1, 7, 1), (1, 7, 2), True),  # next clause
        ((1, 7, 4), (1, 8), True),  # next sub-article
        ((1, 7, 4), (1, 8, 1), False),  # skipped heading
        ((5, 7, 1), (5, 11), False),  # too far ahead: likely a cross-reference
        ((1, 9, 4), (2, 1), True),  # next article, heading not detected
        ((1, 7, 4), (1, 7, 3), False),  # backwards
    ],
)
def test_plausible_next(prev, new, expected):
    assert plausible_next(prev, new) is expected


@pytest.mark.parametrize(
    ("rest", "expected"),
    [
        ("Changes Of Driver", True),
        ("During a Championship each Competitor", True),
        ("“Fast Lane” rules", True),
        ("2022 PU Testing is over.", True),
        ("2026 to the end", False),
        (None, True),
        ("will be followed.", False),
        ("(p), and must:", False),
        ("and B1.7.4. must also", False),
        ("Fuel Tank Side No Yes Yes Yes No", False),
    ],
)
def test_looks_like_article_start(rest, expected):
    assert looks_like_article_start(rest) is expected


def test_a_space_before_the_colon_of_a_heading():
    """As in the first issues of 2024: "ARTICLE B1 : ORGANISATION"."""
    [chunk] = chunks_of("ARTICLE B1 : ORGANISATION\nB1.1 General\nB1.1.1 The Race is run.\n")
    assert chunk.article_id == "B1.1.1"
    assert chunk.heading_path[0].startswith("ARTICLE B1")
    [chunk] = chunks_of("APPENDIX B2 : SIGNALS\nThe Race is started with lights.\n")
    assert chunk.article_id == "Appendix B2"
