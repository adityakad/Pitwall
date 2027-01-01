"""The measurement of the search alone: does the right rule reach the model?"""

from pathlib import Path

import pytest

from fakes import make_chunk
from pitwall.evals.search import (
    EVERYDAY,
    HELD_OUT,
    OPEN,
    RULEBOOK,
    Limits,
    Result,
    SearchQuestion,
    failures,
    load_groups,
    look_up,
    render,
)
from pitwall.retrieval import RetrievedChunk

QUESTION = SearchQuestion(
    id="q1", question="How heavy?", expected_article_ids=["C4.1"], document="technical"
)


def hit(article_id, **kw):
    return RetrievedChunk(chunk=make_chunk(article_id, "text", **kw), score=1.0, scores={})


def result(read, place=None, name="q1"):
    return Result(id=name, question="How heavy?", expected=["C4.1"], place=place, read=read)


def test_a_place_counts_articles_and_not_their_parts():
    hits = [
        hit("B1.1", chunk_id="sporting:B1.1#1"),
        hit("B1.1", chunk_id="sporting:B1.1#2"),
        hit("C4.1.2"),  # a clause of the expected article
    ]
    found = look_up(QUESTION, lambda q: hits, lambda q, found: found[:2])
    assert (found.place, found.read) == (2, False)
    assert look_up(QUESTION, lambda q: hits, lambda q, found: found).read
    nothing = look_up(QUESTION, lambda q: [], lambda q, found: found)
    assert (nothing.place, nothing.read) == (None, False)


def test_a_question_about_one_season_needs_that_seasons_rule():
    asked = QUESTION.model_copy(update={"expected_article_ids": ["B8.2.7@2027"]})
    other = [hit("B8.2.7")]
    assert look_up(asked, lambda q: other, lambda q, found: found).place is None
    right = [hit("B8.2.7", chunk_id="sporting:B8.2.7@2027", applies_from=2027)]
    assert look_up(asked, lambda q: right, lambda q, found: found).place == 1


def test_the_report_counts_but_does_not_list_the_held_out_misses():
    found = {
        OPEN: [result(True, 1, "q1"), result(False, 9, "q2"), result(False, None, "q3")],
        HELD_OUT: [result(False, 7, "q4"), result(True, 3, "q5")],
    }
    page = render(found)
    assert f"| {OPEN} | 1 / 3 (33%) | 1 / 3 (33%) | 1 / 3 (33%) |" in page
    assert f"| {HELD_OUT} | 0 / 2 (0%) | 1 / 2 (50%) | 1 / 2 (50%) |" in page
    assert "`q2` How heavy? (C4.1: place 9)" in page and "(C4.1: not found)" in page
    assert "q4" not in page


@pytest.mark.parametrize(("least", "failed"), [(0.5, 0), (0.51, 1)])
def test_a_worse_search_fails_the_check(least, failed):
    found = {OPEN: [result(True, 1), result(False)]}
    assert len(failures(found, Limits(read={OPEN: least}))) == failed


def test_the_questions_and_limits_in_the_repo_fit_together():
    groups = load_groups()
    limits = Limits.model_validate_json(Path("evals/search_thresholds.json").read_text())
    assert set(limits.read) == set(groups)
    assert len(groups[OPEN]) == len(groups[HELD_OUT]) == 59
    assert len(groups[RULEBOOK]) == 85 and len(groups[EVERYDAY]) >= 170
    everything = [q for group in groups.values() for q in group]
    assert len({q.id for q in everything}) == len({q.question.lower() for q in everything})
    assert len({q.id for q in everything}) == len(everything)
