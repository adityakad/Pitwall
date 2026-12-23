"""Rules the FIA has crossed out: found while reading the PDFs, and named when someone asks."""

import json

import pytest

from fakes import make_chunk
from pitwall.ingest.deleted import asked_about, deleted_rules, load_deleted, save_deleted
from pitwall.ingest.models import DocumentInfo, Page

DOC = DocumentInfo(
    key="sporting", section="B", title="2026 F1 Regulations", issue="Issue 09", filename="b.pdf"
)
RAIN = """B1.5.11 Rain Hazard
If rain is likely, a “Rain Hazard” may be
declared.
a. At each AFC it is declared two (2) hours before.
B1.5.12 Wet Tyres Tested
They were tested."""
GRIP = make_chunk(
    chunk_id="sporting:B1.5.11",
    article_id="B1.5.11",
    title="Grip Conditions",
    text="B1.5.11 Grip Conditions\nThe Race Director may declare “Low Grip Conditions”.",
)


def found(struck, chunks=(GRIP,)):
    pages = [Page(number=7, text="rules"), Page(number=8, text="rules", struck=struck)]
    return deleted_rules(pages, DOC, list(chunks), "https://fia.example/b.pdf")


def test_whole_rules_are_kept_with_their_opening_and_who_has_the_number_now():
    rain, wet = found(RAIN)
    assert (rain.article_id, rain.title, rain.page) == ("B1.5.11", "Rain Hazard", 8)
    assert rain.text == "If rain is likely, a “Rain Hazard” may be declared."
    assert (rain.issue, rain.pdf_url) == ("Issue 09", "https://fia.example/b.pdf")
    assert rain.number_now == "Grip Conditions"
    assert (wet.title, wet.text, wet.number_now) == ("Wet Tyres Tested", "They were tested.", None)


@pytest.mark.parametrize(
    "struck",
    [
        "",
        "305km",  # a number that was replaced
        "However, the car may only be worked on in the garage.",  # a clause
        "B9.2.1 At each Competition each Competitor may not have more than fifty-nine staff.",
        "B1.5.11 Rain Hazard",  # only the heading: the rule under it was kept, and renamed
        "B1.5.11 Low Grip Conditions\nThe Race Director may declare them.",  # still in the rules
    ],
)
def test_other_edits_are_not_deleted_rules(struck):
    assert found(struck) == []


def test_a_rule_cut_from_a_later_season_still_applies():
    future = make_chunk("B2", "x", chunk_id="sporting:B2@2027", applies_from=2027, page_start=8)
    assert found(RAIN, [future]) == []


@pytest.mark.parametrize(
    "question, named",
    [
        ("What is a Rain Hazard?", True),
        ("who declares rain hazards", True),
        ("When does the rain-hazard rule apply?", True),
        ("Is rain a hazard?", False),
        ("What happens in the rain?", False),
        ("", False),
    ],
)
def test_question_must_name_the_rule(question, named):
    rules = found(RAIN)
    assert asked_about(question, rules) == (rules[0] if named else None)


def test_a_one_word_name_is_too_common_to_go_by():
    [rule] = found("B1.5.11 Testing\nTeams may test.", [])
    assert asked_about("How much testing is allowed?", [rule]) is None


def test_saved_beside_the_chunks_and_optional(tmp_path):
    path = tmp_path / "deleted.json"
    assert load_deleted(path) == []
    save_deleted(path, found(RAIN))
    assert load_deleted(path) == found(RAIN)
    assert json.loads(path.read_text())[0]["title"] == "Rain Hazard"
