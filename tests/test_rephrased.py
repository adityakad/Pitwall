"""Whether a question asked again in other words is told from one that only looks like it."""

import json
from pathlib import Path

import pytest

from pitwall.evals.rephrased import (
    Score,
    by_meaning,
    by_words,
    load_wordings,
    measure,
    page,
    pairs,
    score,
)
from pitwall.rephrased import find, meaning, same

ROOT = Path(__file__).resolve().parents[1]
WORDINGS = load_wordings(ROOT / "evals/same_question.jsonl")
SEASON = json.loads((ROOT / "data/sources.json").read_text())["season"]


def alike(a, b):
    return same(meaning(a, 2026), meaning(b, 2026))


def test_none_of_the_near_misses_is_taken_for_the_same_question():
    """A miss costs one call to the model; a mix-up is a wrong answer. The list is written for the
    season in force: "How long is the race in 2027?" is another question only while it is 2026."""
    _, apart = pairs(WORDINGS)
    assert len(apart) > 600
    assert [pair for pair in apart if by_words(SEASON)(*pair)] == []


def test_more_than_half_of_the_rewordings_are_recognised():
    ours, _ = pairs(WORDINGS)
    assert score("words", ours, [], by_words(SEASON)).recognised > len(ours) / 2


@pytest.mark.parametrize(
    ("asked", "known"),
    [
        ("How fast can cars go in the pit lane?", "What is the speed limit in the pit lane?"),
        ("pit lane speed limit", "What is the speed limit in the pit lane?"),
        ("What's the car's minimum weight?", "What is the minimum mass of the car?"),
        ("What is the race distance in 2027?", "How long is the race in 2027?"),
        ("How long is the race next year?", "How long is the race in 2027?"),
        ("What is the cost cap for teams in 2026?", "What is the budget cap for teams?"),
    ],
)
def test_other_words_for_the_same(asked, known):
    assert alike(asked, known) and alike(known, asked)


@pytest.mark.parametrize(
    ("asked", "known"),
    [
        ("How long is the race in 2028?", "How long is the race in 2027?"),  # another season
        ("How long is the race?", "How long is the race in 2027?"),
        ("Is traction control banned?", "Is traction control allowed?"),  # yes is no
        ("Can cars not use traction control?", "Can cars use traction control?"),
        ("How many engines can a team use?", "How many engines can a driver use?"),
        ("What is the minimum mass of the driver?", "What is the minimum mass of the car?"),
        ("What does B8.2.3 say?", "What does B8.2.2 say?"),
        ("What does drs mean?", "What is DRS?"),  # a single word: too little to go by
    ],
)
def test_one_word_can_make_it_another_question(asked, known):
    assert not alike(asked, known) and not alike(known, asked)


def test_the_closest_wording_comes_first():
    questions = (
        "What is the maximum wheelbase?",
        "What is the maximum wheelbase of the car?",
        "What is the minimum wheelbase of the car?",
    )
    known = {q: meaning(q, 2026) for q in questions}
    assert find("What is the car's longest wheelbase?", known, 2026) == [questions[1], questions[0]]


def test_the_measurement_counts_both_kinds_of_mistake():
    [one] = [w for w in WORDINGS if w.question == "Is traction control allowed?"]
    words, *similar = measure([one], by_meaning([one], lambda q: [1.0]), SEASON)  # all alike
    ours, apart = pairs([one])
    assert words == Score(method="the words", recognised=len(ours), mixed_up=0)
    assert {(s.recognised, s.mixed_up) for s in similar} == {(len(ours), len(apart))}


def test_the_evals_page_shows_the_pairs_as_they_are():
    saved = json.loads((ROOT / "web/data/rephrased.json").read_text())
    now = page(WORDINGS, lambda a, b: 0.0, SEASON)
    assert (saved["questions"], saved["words"]) == (now["questions"], now["words"])
    for kind in ("same", "different"):
        assert [row[:2] for row in saved[kind]] == [list(row[:2]) for row in now[kind]]
